from django.db.models import prefetch_related_objects
from django.templatetags.static import static
from django.utils import timezone
from rest_framework import serializers
from rest_framework.serializers import ListSerializer

from bookmarks.models import (
    Bookmark,
    BookmarkAsset,
    BookmarkBundle,
    Tag,
    UserProfile,
    build_tag_string,
    sanitize_tag_name,
)
from bookmarks.services import bookmarks, bundles
from bookmarks.services.tags import get_or_create_tag
from bookmarks.services.wayback import generate_fallback_webarchive_url
from bookmarks.utils import app_version


class TagListField(serializers.ListField):
    child = serializers.CharField()


class BookmarkListSerializer(ListSerializer):
    def to_representation(self, data):
        # Prefetch nested relations to avoid n+1 queries
        prefetch_related_objects(data, "tags")

        return super().to_representation(data)


class EmtpyField(serializers.ReadOnlyField):
    def to_representation(self, value):
        return None


class LinkStatusField(serializers.ChoiceField):
    def get_value(self, dictionary):
        # Reject empty strings in form data as well, instead of treating them
        # like null
        if dictionary.get(self.field_name) == "":
            return ""
        return super().get_value(dictionary)


class BookmarkBundleSerializer(serializers.ModelSerializer):
    class Meta:
        model = BookmarkBundle
        fields = [
            "id",
            "name",
            "search",
            "any_tags",
            "all_tags",
            "excluded_tags",
            "filter_unread",
            "filter_shared",
            "order",
            "date_created",
            "date_modified",
        ]
        read_only_fields = [
            "id",
            "date_created",
            "date_modified",
        ]

    def create(self, validated_data):
        bundle = BookmarkBundle(**validated_data)
        bundle.order = validated_data.get("order", None)
        return bundles.create_bundle(bundle, self.context["user"])


class BookmarkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bookmark
        fields = [
            "id",
            "url",
            "title",
            "description",
            "notes",
            "web_archive_snapshot_url",
            "favicon_url",
            "preview_image_url",
            "is_archived",
            "unread",
            "shared",
            "tag_names",
            "date_added",
            "date_modified",
            "website_title",
            "website_description",
            "link_status",
            "link_checked_at",
        ]
        read_only_fields = [
            "web_archive_snapshot_url",
            "favicon_url",
            "preview_image_url",
            "tag_names",
            "website_title",
            "website_description",
            "link_checked_at",
        ]
        list_serializer_class = BookmarkListSerializer

    # Custom tag_names field to allow passing a list of tag names to create/update
    tag_names = TagListField(required=False)
    # Custom fields to generate URLs for favicon, preview image, and web archive snapshot
    favicon_url = serializers.SerializerMethodField()
    preview_image_url = serializers.SerializerMethodField()
    web_archive_snapshot_url = serializers.SerializerMethodField()
    # Add dummy website title and description fields for backwards compatibility but keep them empty
    website_title = EmtpyField()
    website_description = EmtpyField()
    # these are optional
    date_added = serializers.DateTimeField(required=False)
    date_modified = serializers.DateTimeField(required=False)
    link_status = LinkStatusField(
        choices=Bookmark.LINK_STATUS_CHOICES, required=False, allow_null=True
    )

    def to_representation(self, instance: Bookmark):
        data = super().to_representation(instance)
        # Link status is private to the owner of the bookmark
        request = self.context.get("request")
        if not request or request.user.id != instance.owner_id:
            data["link_status"] = None
            data["link_checked_at"] = None
        return data

    def get_favicon_url(self, obj: Bookmark):
        if not obj.favicon_file:
            return None
        request = self.context.get("request")
        favicon_file_path = static(obj.favicon_file)
        favicon_url = request.build_absolute_uri(favicon_file_path)
        return favicon_url

    def get_preview_image_url(self, obj: Bookmark):
        if not obj.preview_image_file:
            return None
        request = self.context.get("request")
        preview_image_file_path = static(obj.preview_image_file)
        preview_image_url = request.build_absolute_uri(preview_image_file_path)
        return preview_image_url

    def get_web_archive_snapshot_url(self, obj: Bookmark):
        if obj.web_archive_snapshot_url:
            return obj.web_archive_snapshot_url

        return generate_fallback_webarchive_url(obj.url, obj.date_added)

    def create(self, validated_data):
        tag_names = validated_data.pop("tag_names", [])
        tag_string = build_tag_string(tag_names)
        # Link status can only be set on existing bookmarks
        validated_data.pop("link_status", None)
        bookmark = Bookmark(**validated_data)

        disable_scraping = self.context.get("disable_scraping", False)
        disable_html_snapshot = self.context.get("disable_html_snapshot", False)

        saved_bookmark = bookmarks.create_bookmark(
            bookmark,
            tag_string,
            self.context["user"],
            disable_html_snapshot=disable_html_snapshot,
        )
        # Unless scraping is explicitly disabled, enhance bookmark with website
        # metadata to preserve backwards compatibility with clients that expect
        # title and description to be populated automatically when left empty
        if not disable_scraping:
            bookmarks.enhance_with_website_metadata(saved_bookmark)
        return saved_bookmark

    def update(self, instance: Bookmark, validated_data):
        tag_names = validated_data.pop("tag_names", instance.tag_names)
        tag_string = build_tag_string(tag_names)
        set_link_status = "link_status" in validated_data
        link_status = validated_data.pop("link_status", None)

        for field_name, field in self.fields.items():
            if not field.read_only and field_name in validated_data:
                setattr(instance, field_name, validated_data[field_name])

        bookmark = bookmarks.update_bookmark(instance, tag_string, self.context["user"])

        # Applied after saving, as changing the URL clears the link status
        if set_link_status:
            bookmark.link_status = link_status
            bookmark.link_checked_at = timezone.now() if link_status else None
            Bookmark.objects.filter(pk=bookmark.pk).update(
                link_status=bookmark.link_status,
                link_checked_at=bookmark.link_checked_at,
            )

        return bookmark

    def validate(self, attrs):
        # When creating a bookmark, the service logic prevents duplicate URLs by
        # updating the existing bookmark instead. When editing a bookmark,
        # there is no assumption that it would update a different bookmark if
        # the URL is a duplicate, so raise a validation error in that case.
        if self.instance and "url" in attrs:
            is_duplicate = (
                Bookmark.query_existing(self.instance.owner, attrs["url"])
                .exclude(pk=self.instance.pk)
                .exists()
            )
            if is_duplicate:
                raise serializers.ValidationError(
                    {"url": "A bookmark with this URL already exists."}
                )

        return attrs


class BookmarkBulkArchiveSerializer(serializers.Serializer):
    bookmark_ids = serializers.ListField(
        # Limit to the 64-bit range, larger values make the database query fail
        child=serializers.IntegerField(min_value=-(2**63), max_value=2**63 - 1),
        allow_empty=False,
    )


class BookmarkAssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = BookmarkAsset
        fields = [
            "id",
            "bookmark",
            "date_created",
            "file_size",
            "asset_type",
            "content_type",
            "display_name",
            "status",
        ]


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name", "date_added", "bookmark_count"]
        read_only_fields = ["date_added"]

    bookmark_count = serializers.SerializerMethodField()

    def get_bookmark_count(self, obj: Tag) -> int:
        # Tags returned by create are not annotated by the view set
        if hasattr(obj, "bookmark_count"):
            return obj.bookmark_count
        return obj.bookmark_set.count()

    def validate_name(self, value):
        # Only validate renames, creating an existing tag returns that tag
        if not self.instance:
            return value

        name = sanitize_tag_name(value)
        is_duplicate = (
            Tag.objects.filter(name__iexact=name, owner=self.context["user"])
            .exclude(pk=self.instance.pk)
            .exists()
        )
        if is_duplicate:
            raise serializers.ValidationError(f'Tag "{name}" already exists.')

        return name

    def create(self, validated_data):
        return get_or_create_tag(validated_data["name"], self.context["user"])


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = [
            "theme",
            "bookmark_date_display",
            "bookmark_link_target",
            "web_archive_integration",
            "tag_search",
            "enable_sharing",
            "enable_public_sharing",
            "enable_favicons",
            "display_url",
            "permanent_notes",
            "search_preferences",
            "version",
        ]

    version = serializers.ReadOnlyField(default=app_version)
