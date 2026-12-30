# didit

Checks whether an Android phone really did what a phone tool for AI agents said it did.

A tool can say "ok" because its command ran, even when the tap landed on another button or half the text was lost. An agent believes that "ok" and carries on. didit sends actions through a tool to a small test app, which records every tap, scroll and character it receives. Then it compares the two.

This is a real run on a Samsung SM-G990E with Android 16 and phone-cli 0.7.1 (progress lines left out):

```
$ ./didit run --phone-cli 0.7.1 --routes adb,daemon --cases "moved, by ref,moved, by text,1,199 characters"

                  adb          daemon
tap               pass 3/3     pass 3/3
tap by ref        pass 3/3     pass 3/3
moved, by ref     refused 3/3  LIED 3/3
moved, by text    pass 3/3     LIED 3/3
plain             pass 3/3     pass 3/3
300 characters    pass 3/3     pass 3/3
1,199 characters  LIED 3/3     LIED 3/3
```

Both problems were reported to Lusor, with fixes, and are gone in 0.7.2: [moved button](https://github.com/lusor-ai/phone-cli/issues/12) and [long text](https://github.com/lusor-ai/phone-cli/issues/13).

Later runs on 0.7.2 found four more, which were reported and are fixed in 0.7.3. The same phone, before and after (three tries each):

| Problem | Route | 0.7.2 | 0.7.3 |
| --- | --- | --- | --- |
| [Text with a tab](https://github.com/lusor-ai/phone-cli/issues/33) could press a button | all four of phone-cli's | LIED | refused, which is right |
| [Accents and emoji](https://github.com/lusor-ai/phone-cli/issues/34) typed nothing | `direct` | LIED | refused, with a clear error |
| [`%s`](https://github.com/lusor-ai/phone-cli/issues/35) became a space | `direct` | LIED | pass |
| [1,199 characters](https://github.com/lusor-ai/phone-cli/issues/36) timed out | `daemon-dex` | failed | pass |

Two problems were still open on 30 December 2026, with phone-cli 0.7.3 and lusor-ai 0.2.11:

- A tap on a covered button lands on what covers it, on every route ([known](https://github.com/lusor-ai/lusor/issues/76)).
- In lusor-ai, text with a tab can still press a button. Lusor has [fixed this in the source](https://github.com/lusor-ai/lusor/releases/tag/v0.7.33), but the fix is not on npm yet.

Full reports: [0.7.3](examples/phone-cli-0.7.3-lusor-ai-0.2.11-android16.md) and [0.7.2](examples/phone-cli-0.7.2-lusor-ai-0.2.11-android16.md).

This is an independent project, not made by Lusor. It tests two of their open tools, [phone-cli](https://github.com/lusor-ai/phone-cli) and [lusor-ai](https://github.com/lusor-ai/lusor).

## Run it

You need Linux or macOS, Python 3.10 or newer, Node.js with npm, `adb`, and an Android 8 or newer phone with USB debugging on. It has only been run on Linux so far.

1. Get the test app, in one of two ways:
   - Download `didit.apk` from this repo's Releases page and save it as `app/out/didit.apk`.
   - Build it with `app/build.sh`. This needs JDK 17, `zip`, and the Android SDK with `build-tools;34.0.0` and `platforms;android-34`.
2. Install the tools to test. They go into `tools/`, not into your system:

       ./didit setup

3. Connect the phone, unlock it, and run:

       ./didit run --routes adb --repeat 1

   That is a quick look, about two minutes. `./didit run` does everything three times, in about 30 minutes.

The report is saved in `reports/`, as Markdown to read and JSON to compare.

**What it does to your phone:** it installs a test app called didit and removes it at the end, also after an error or Ctrl-C. Don't touch the phone during a run. Keep the computer plugged in and awake too: if the connection is lost, nothing can be removed until the next run. It stops if another app is in front. Play Protect may ask to send the test app to Google, and the run waits up to three minutes for your answer. "Don't send" works.

**What it does to your computer:** the `direct` route has to stop the `adb` server while it uses the phone, and starts it again after each action. Leave that route out if something else is using `adb`:

    ./didit run --routes adb,daemon,lusor-ai

It needs no account or API key, and didit itself sends nothing anywhere. Reports name the phone model and Android version, never the serial number.

## Useful options

    ./didit run --routes adb,daemon --cases "moved, by ref" --repeat 10
    ./didit run --phone-bin /path/to/phone --label "my fix"
    ./didit setup --phone-cli 0.7.0
    ./didit run --phone-cli 0.7.0
    ./didit compare reports/old.json reports/new.json

The `daemon-dex` route needs Lusor's helper file, `classes.dex`. From 0.7.2 on, phone-cli downloads it to `~/.phone-cli/` when it first starts, which `./didit setup` takes care of. For older versions or your own build, give its path with `--helper-dex`, or that route is skipped.

The sideways cases turn the screen for the test app only. Your phone's rotation setting stays as it is.

## Read the results

- `pass`: the tool said ok, and the app got the right thing.
- `LIED`: the tool said ok, and the app got something else or nothing.
- `refused`: the tool reported an error, and nothing reached the app. This is the right answer when a button has moved or is covered, or when the text has a tab, which could press a button. In other cases, a refusal every time means a missing feature.
- `false alarm`: the tool reported an error, but the app got the right thing.
- `failed`: the tool hung or crashed, or it reported an error and the app got something wrong.
- `skipped`: not tested, with the reason.

`LIED` describes the result, not anyone's intent. Harder cases have an easier control case. If the control has problems too, the report calls the result "not conclusive".

## Add a case or a route

A case is one entry in `CASES` in `rig/cases.py`: a name, the action, and what the app should receive.

A route is a subclass of `Route` in `rig/routes/`, with six short methods: `version`, `look`, `tap_ref`, `tap_text`, `type_text` and `scroll`. Add its name to `ROUTES` in `rig/cli.py` and create it in `run`.

Run the tests without a phone. They include a fake tool that always lies, which didit must catch:

    python3 -m unittest discover tests

## Limits

- Results are for one phone and one Android version. Other phones can behave differently.
- A few repeats can miss a problem that happens rarely.
- It does not test iPhones, cloud phones, AI models or speed.

Built with Claude Code. MIT licence.
