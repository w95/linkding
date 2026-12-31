---
title: Search
---

linkding provides a comprehensive search function for finding bookmarks. This guide gives on overview of the search capabilities and provides some examples.

## Search Expressions

Every search query is made up of one or more expressions. An expression can be a single word, a phrase, a tag, or a combination of these using boolean operators. The table below summarizes the different expression types:

| Expression   | Example                            | Description                                                |
|--------------|------------------------------------|------------------------------------------------------------|
| Word         | `history`                          | Search for a single word in title, description, notes, URL |
| Whole word   | `"cat"`                            | Search for a whole word by enclosing it in quotes          |
| Phrase       | `"history of rome"`                | Search for an exact phrase by enclosing it in quotes       |
| Tag          | `#book`                            | Search for a tag                                           |
| Title only   | `title:history`                    | Search only in titles                                      |
| Address only | `url:github.com`                   | Search only in URLs                                        |
| AND operator | `#history and #book`               | Both expressions must match                                |
| OR operator  | `#book or #article`                | Either expression must match                               |
| NOT operator | `not #article`                     | Expression must not match                                  |
| Grouping     | `#history and (#book or #article)` | Control evaluation order using parenthesis                 |

When combining multiple words, phrases or tags without an explicit operator, the `and` operator is assumed. For example:
```
history rome #book
```
is equivalent to:
```
history and rome and #book
```

Some additional rules to keep in mind:
- Words, phrases, tags, and operators are all case-insensitive.
- Tags must be prefixed with a `#` symbol. If the *lax* tag search mode is enabled in the settings, the `#` prefix is optional. In that case searching for a word will return both bookmarks containing that word or bookmarks tagged with that word.
- An operator (`and`, `or`, `not`) can not be used as a search term as such. To explicitly search for these words, enclose them in quotes, either alone or as part of a phrase: `"and"`, `"good or bad"`, `"not found"`.

## Special Keywords

| Keyword     | Description                                                                       |
|-------------|-----------------------------------------------------------------------------------|
| `!unread`   | Unread bookmarks                                                                  |
| `!untagged` | Bookmarks without tags                                                            |
| `!broken`   | Your bookmarks whose link is marked as broken, never bookmarks of other users     |

Keywords can be combined with other expressions, for example `!broken and #book`.

To find and remove dead links, select bookmarks, choose "Check links" in the bulk edit bar and execute it. The links are
checked gradually in the background, so reload the page later to see the results. Then search for `!broken`, select all
bookmarks and delete them. "Check links" is not available if background tasks are disabled. Links are never checked
automatically.

Keywords are not supported in the search terms of bundles.

## Whole Words

A word without quotes also matches longer words that contain it: `cat` finds "category". Put a single word in double or single quotes to find only that whole word: `"cat"` or `'cat'` finds "cat", "Cat." or "cat-food", but not "category" or "concat". Spaces, punctuation, hyphens, underscores and slashes separate words, while letters and digits directly next to the word make it part of a longer one. Signs within the quotes are searched literally, for example `"c++"` or `"node.js"`.

- Quoted text containing spaces is a phrase, which still matches inside longer words. To get partial matches for a single word, remove the quotes.
- Related word forms are not found: `"cat"` does not find "cats".
- In languages written without spaces, such as Chinese or Japanese, search without quotes.
- In *lax* tag search mode, a quoted word also finds bookmarks that have a tag of exactly that name.
- Legacy search and the search terms of bundles are not affected. Saving a quoted search as a bundle does not keep whole-word matching.

## Searching Only Titles or Addresses

Start a word or phrase with `title:` to search only in bookmark titles, or with `url:` to search only in bookmark addresses:

```
title:"history of rome"
```
Search bookmarks that have the exact phrase "history of rome" in their title.

```
url:github.com
```
Search bookmarks whose address contains "github.com".

- Only the title or the address is searched, not the description, notes or tags, even in *lax* tag search mode.
- Write the value directly after the colon. `title:` or `url:` followed by a space or nothing is searched as ordinary text.
- Quotes work as usual: `title:"cat"` or `url:"cat"` finds only the whole word, not "cats".
- They can be combined with each other, with words and tags, and with `and`, `or`, `not` and parentheses, for example `url:github.com (title:python or #book) not title:draft`.
- Bookmarks without a stored title are not found by `title:`, even though the list shows their address in place of a title.
- An unquoted `#` or `!` in a `url:` value starts a tag or keyword. To search for these characters, quote the value, for example `url:"example.com/page#intro"`. Note that a quoted value without spaces only matches whole words.
- Legacy search and the search terms of bundles do not support these prefixes. A bundle saved from such a search treats it as literal text.

## Examples

Here are some example search queries and their meanings:

```
history rome #book
```
Search bookmarks that contain both "history" and "rome", and are tagged with "book".

```
"history of rome" #book
```
Search bookmarks that contain the exact phrase "history of rome" and are tagged with "book".

```
#article or #book
```
Search bookmarks that are tagged with either "article" or "book".

```
rome (#article or #book)
```
Search bookmarks that contain "rome" and are tagged with either "article" or "book".

```
history rome not #article
```
Search bookmarks that contain both "history" and "rome", but are not tagged with "article".

```
history rome not (#article or #book)
```
Search bookmarks that contain both "history" and "rome", but are not tagged with either "article" or "book".

## Legacy Search

A new search engine that supports the above expressions was introduced in linkding v1.44.0.
If you run into any issues with the new search, you can switch back to the old one by enabling legacy search in the settings.
Please report any issues you encounter with the new search on [GitHub](https://github.com/sissbruecker/linkding/issues) so they can be addressed.
This option will be removed in a future version.
