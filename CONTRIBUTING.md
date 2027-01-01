# Contributing to py-nightscout

Thanks for helping out. These are the rules maintainers use to review pull requests, so you can check your change against them before you open one.

## What fits the project

py-nightscout is a small async client for [Nightscout](https://github.com/nightscout/cgm-remote-monitor)'s documented API. Reading data, adding missing fields and writing data all fit, as long as writes follow the extra rules below.

Dosing advice, analytics and code that only Home Assistant needs belong somewhere else. New dependencies need a good reason.

## What blocks a merge

1. A test fails, or the pull request changes behaviour without a test for it. Failures that already exist on `master` don't count against you.
2. It leaks a secret, weakens TLS, or adds a dependency with a known vulnerability.
3. It breaks the public API, or something the Home Assistant integration uses, without the maintainers agreeing to a new major version.
4. It crashes when Nightscout leaves a field out or sends `null`, or it silently returns wrong data.
5. It doesn't fit the project as described above.

Comments about style, naming or wording are suggestions and won't hold up a merge.

## Extra rules for writing data

Nightscout accepts some bad input without an error, and a wrong or duplicate treatment can mislead someone about their insulin. Code that writes data must also:

1. Refuse every redirect, and raise an `aiohttp` error for any unexpected response.
2. Send each request once, with no automatic retry.
3. Require `created_at` with a timezone on every entry, and check all entries before sending any.
4. Document when Nightscout overwrites, duplicates, splits or drops data.
5. Have tests for the exact data sent and for what happens when a request fails.

Deletes and bulk updates need a maintainer to agree to them first, so please open an issue before writing the code.
