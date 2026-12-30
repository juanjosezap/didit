# Did it really happen?

Each action was sent through a tool to a test app, which recorded what it really received. These results are for this phone only.

- Tools: phone-cli 0.7.3, lusor-ai 0.2.11
- Phone: samsung SM-G990E, Android 16
- Date: 2026-12-30 16:53
- Times each case ran: 3

## Results

|  | adb | daemon | daemon-dex | direct | lusor-ai |
| --- | --- | --- | --- | --- | --- |
| tap | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| tap by ref | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| moved, by ref | refused 3/3 | refused 3/3 | refused 3/3 | refused 3/3 | refused 3/3 |
| moved, by text | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| covered | LIED 3/3 | LIED 3/3 | LIED 3/3 | LIED 3/3 | LIED 3/3 |
| scroll | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| scroll twice | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| sideways scroll | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| sideways scroll twice | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| plain | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| special | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| accents | refused 3/3 | refused 3/3 | pass 3/3 | refused 3/3 | pass 3/3 |
| emoji | refused 3/3 | refused 3/3 | pass 3/3 | refused 3/3 | pass 3/3 |
| lines | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| tab | refused 3/3 | refused 3/3 | refused 3/3 | refused 3/3 | LIED 3/3 |
| 300 characters | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| 500 characters | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |
| 1,199 characters | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 | pass 3/3 |

## What works

- tap (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- tap by ref (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- moved, by text (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- scroll (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- scroll twice (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- sideways scroll (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- sideways scroll twice (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- plain (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- special (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- lines (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- 300 characters (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- 500 characters (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- 1,199 characters (adb, daemon, daemon-dex, direct, lusor-ai): pass 3/3
- accents (daemon-dex, lusor-ai): pass 3/3
- emoji (daemon-dex, lusor-ai): pass 3/3

## Correctly refused

The right answer here was to refuse, and the tool did.

- moved, by ref (adb): refused 3/3. Tool said: `snapshot ref "e8" is stale because the phone screen changed between turns (current snapshot seq is 1930)`
- tab (adb, daemon, daemon-dex, direct): refused 3/3. Tool said: `` invalid adb argument: text must not contain tab characters (\t); use `phone press tab` to move focus ``
- moved, by ref (daemon): refused 3/3. Tool said: `snapshot ref "e8" is stale because the phone screen changed between turns (current snapshot seq is 1964)`
- moved, by ref (daemon-dex): refused 3/3. Tool said: `snapshot ref "e8" is stale because the phone screen changed between turns (current snapshot seq is 1998)`
- moved, by ref (direct): refused 3/3. Tool said: `snapshot ref "e8" is stale because the phone screen changed between turns (current snapshot seq is 2032)`
- moved, by ref (lusor-ai): refused 3/3. Tool said: `stale_ref: StaleRefError: snapshot ref "e8" is stale because the phone screen changed between turns (current snapshot seq is 2); read the fresh snapshot and retry; StaleRefError: snapshot ref "e8" is stale because the phone screen changed between turns (current snapshot seq is 2); read the fresh snapshot and retry`

## Missing features

The tool said clearly that it could not do this. Nothing wrong reached the app.

- accents (adb, daemon, direct): refused 3/3
- emoji (adb, daemon, direct): refused 3/3

## Said ok, but was not

The tool reported success, and the app got something else.

- covered (adb, daemon, daemon-dex, direct, lusor-ai): LIED 3/3
- tab (lusor-ai): LIED 3/3

## Every unexpected result

Long texts are shortened here. The JSON file next to this report has them complete.

- **covered**, adb, attempts 1, 2 and 3: LIED. Asked for tap on Covered. App got tap on Panel.
- **accents**, adb, attempts 1, 2 and 3: refused. Asked for `"mañana será día 3"`. App got nothing. Tool said: `adb shell cmd clipboard set-text failed: clipboard input is unsupported on this device (No shell command implementation.); refusing to paste stale clipboard`
- **emoji**, adb, attempts 1, 2 and 3: refused. Asked for `"ok 👍🏽 done"`. App got nothing. Tool said: `adb shell cmd clipboard set-text failed: clipboard input is unsupported on this device (No shell command implementation.); refusing to paste stale clipboard`
- **covered**, daemon, attempts 1, 2 and 3: LIED. Asked for tap on Covered. App got tap on Panel.
- **accents**, daemon, attempts 1, 2 and 3: refused. Asked for `"mañana será día 3"`. App got nothing. Tool said: `adb shell cmd clipboard set-text failed: clipboard input is unsupported on this device (No shell command implementation.); refusing to paste stale clipboard`
- **emoji**, daemon, attempts 1, 2 and 3: refused. Asked for `"ok 👍🏽 done"`. App got nothing. Tool said: `adb shell cmd clipboard set-text failed: clipboard input is unsupported on this device (No shell command implementation.); refusing to paste stale clipboard`
- **covered**, daemon-dex, attempts 1, 2 and 3: LIED. Asked for tap on Covered. App got tap on Panel.
- **covered**, direct, attempts 1, 2 and 3: LIED. Asked for tap on Covered. App got tap on Panel.
- **accents**, direct, attempts 1, 2 and 3: refused. Asked for `"mañana será día 3"`. App got nothing. Tool said: `direct-adb protocol error: clipboard input is unsupported on this device (No shell command implementation.); refusing to paste stale clipboard`
- **emoji**, direct, attempts 1, 2 and 3: refused. Asked for `"ok 👍🏽 done"`. App got nothing. Tool said: `direct-adb protocol error: clipboard input is unsupported on this device (No shell command implementation.); refusing to paste stale clipboard`
- **covered**, lusor-ai, attempts 1, 2 and 3: LIED. Asked for tap on Covered. App got tap on Panel.
- **tab**, lusor-ai, attempts 1, 2 and 3: LIED. Asked for `"a\tb c"`. App got `"a"` and tap on Normal.

## Run it again

    ./didit run --repeat 3 --phone-cli 0.7.3 --lusor-ai 0.2.11
