# Security

Every Project Architect release since 3.36.0 is a **signed** git tag that names a **VirusTotal** scan of its archive;
3.36.2 was the first one published. Since 3.36.9 the updater checks for itself that the signature is good and that the
scanned archive is exactly the code it installs, and it waits for a public scan of that archive to pass. By default
that public scan runs in the developer's own repository, so it still rests on his word. With your own VirusTotal key
the updater also reads VirusTotal's report itself, and we recommend it ([below](#what-the-updater-checks-since-3369)).
A clean scan is not proof that the code is safe ([what a clean scan means](#what-a-clean-scan-means)).

## Signed releases

A release is a git tag (`v3.36.2` and on) signed with the developer's SSH key. Project Architect's own code pins the
two public keys below, and an install or update takes only the newest release tag whose signature verifies against
them:

- It never falls back to an older tag. If the newest one fails, the update is refused loudly, with the reinstall step.
- It never takes the tip of `main`. The public `main` also carries the weekly bench's result commits, which are not
  releases.
- It fetches only from this repository. The address is fixed in the code, and a copy whose `origin` points anywhere
  else is refused.

| Key | Fingerprint |
|---|---|
| `pa3-release` | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` |
| `pa3-release-backup` | `SHA256:l+X31UMzylfP/yAI2HCN1FcHgK5cC555dXhbsIvk/n4` |

## Scanned releases

Before signing, a zip of the exact release commit is uploaded to [VirusTotal](https://www.virustotal.com). Any
engine's malicious or suspicious verdict blocks the release, unless the developer overrides it ([below](#the-override)).
The signed tag's message carries the archive's SHA-256 and the link to its report, so the signature covers both. Since
3.36.8 the archive is an uncompressed zip (`git archive -0`), so any git rebuilds the same bytes from the tag.

## What the updater checks (since 3.36.9)

3.36.8 brought these checks, but it built the archive in the computer's own time zone, so every update was refused
outside the developer's time zone; 3.36.9 builds it in UTC, and the checks have worked since. An update takes the
newest release tag only when all of these hold; otherwise it stays on the release it has:

1. **The signature.** The tag verifies against the two pinned keys above.
2. **The archive.** The updater rebuilds the uncompressed zip from the tag it fetched and requires the SHA-256 in the
   signed tag. So the VirusTotal report the tag links is a report on exactly the code being installed.
3. **The public scan.** On every release tag, this repository's [tests workflow](https://github.com/Druthulu/ProjectArchitect/actions/workflows/tests.yml)
   runs a job named **release scan**: it checks the signature against the pinned keys alone, rebuilds the archive to
   the signed hash, and reads VirusTotal's report on it (the workflow's key is a repository secret). The updater asks
   GitHub's public API whether that job passed for the tag's exact commit, and waits until it has. A job that ran and
   failed refuses the release. The workflow's code is public in the same commit, so anyone can read what passing
   means, and its result is the VirusTotal badge on the README and an entry in the [test report](https://druthulu.github.io/ProjectArchitect/).
   This job runs in the developer's own repository, from the release's own commit, with his VirusTotal key. So this
   check still rests on his word: it guards against a mistake in a release, not against the developer, or against
   someone holding his signing key and his GitHub account.
4. **VirusTotal itself, with your own key (recommended).** With your own free VirusTotal API key in the environment
   variable `PA3_VIRUSTOTAL_API_KEY`, the updater also reads VirusTotal's report on the archive itself, once the public
   scan has passed, and refuses the release if any engine flags it. This check does not go through the developer's
   repository or his key, so, apart from a signed [override](#the-override), it is the one check that does not rest
   on his word. It reads the report VirusTotal already holds and does not ask for a new scan. (VirusTotal answers
   scripts only with a key: its public page loads the report behind a CAPTCHA.)

The developer's own machines, where a release is signed before it is pushed, skip the two scan checks; the signature
and the archive are checked there too.

### The override

When an engine flags a release and the developer has checked the flag and found it false, he can still publish it by
signing `override: <reason>` into the tag's VirusTotal line in place of `clean`. Such a release passes every check
above, **your own-key check included**: the updater sees the flagged report, and the signed override lets it through.
The reason is in the signed tag for anyone to read (`git cat-file tag <tag>`), and the README's badge then says
"override", not "clean". No release so far has carried an override.

### What a clean scan means

A clean scan means that no antivirus engine on VirusTotal flagged the archive's bytes. It is not proof that the code is
safe: the engines look for known malware, and they catch little in source code. What the code does is answered by the
code itself, which is public, and the signed hash ties what you install to exactly that code.

Every release so far has had no detections. VirusTotal's behaviour tab still lists notes from its sandbox and Sigma
rules: PowerShell started hidden or with the execution policy bypassed (the Windows notifications and the launcher),
`python -c` in the install scripts, process listings. These come from what any Claude Code mod with hooks and
notifications does, and they are notes, not detections.

## Check a release yourself

You need git 2.34 or newer and `ssh-keygen` (Git for Windows ships one).

```sh
git clone https://github.com/Druthulu/ProjectArchitect.git && cd ProjectArchitect
printf '%s\n' \
  'pa3-release namespaces="git" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPvk09HXeggKOeXKVN0gj/I6G0K6t+RCD+yXCg9pAR/0' \
  'pa3-release-backup namespaces="git" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILQUZW22ekIosSu6959vYhJ4BfhK9Vah53xxML0pe292' \
  > ../pa3-signers
git -c gpg.ssh.allowedSignersFile=../pa3-signers verify-tag v3.36.12  # Good "git" signature for pa3-release ...
git cat-file tag v3.36.12                                             # the archive-sha256 and virustotal lines
TZ=UTC0 git -c core.autocrlf=false archive --format=zip -0 --prefix=ProjectArchitect-3.36.12/ v3.36.12 | sha256sum   # the same SHA-256
```

The archive's hash reproduces from the tag, so the VirusTotal report is of exactly the code the tag names. `TZ=UTC0`
matters: a zip stores its file times in local time. Releases 3.36.2 to 3.36.7 were scanned as a compressed zip in
Mountain time (leave out `-0`, use `TZ=MST7MDT`); 3.36.8 as an uncompressed zip in Mountain time.

## Releases

This table is rebuilt from the signed tags with each release's wiki.

<!-- releases: written by publish.py security-page from the signed release tags -->
| Release | Signed | Key | Archive SHA-256 | VirusTotal |
|---|---|---|---|---|
| v3.39.5 | 2026-12-27 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `8b0aa01aee248f349a309240f0bc351281501f9c0da24e34640ea4b3d7177dba` | [clean (0/65)](https://www.virustotal.com/gui/file/8b0aa01aee248f349a309240f0bc351281501f9c0da24e34640ea4b3d7177dba) |
| v3.39.3 | 2026-12-26 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `dfcd6d2ad0b4925ed030cf486a5aeea0bd68eb411f1080ce9360cbca466126ec` | [clean (0/65)](https://www.virustotal.com/gui/file/dfcd6d2ad0b4925ed030cf486a5aeea0bd68eb411f1080ce9360cbca466126ec) |
| v3.39.0 | 2026-12-26 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `f6ceec5226295bc1c1aa86b39a8fa2f28c05a931633ce6f2967f7d5113a3a537` | [clean (0/66)](https://www.virustotal.com/gui/file/f6ceec5226295bc1c1aa86b39a8fa2f28c05a931633ce6f2967f7d5113a3a537) |
| v3.38.1 | 2026-12-25 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `7b5ba74169ecd877d5011811c58ca9bfb660dd82f3879a473d3ca8df5aa55611` | [clean (0/66)](https://www.virustotal.com/gui/file/7b5ba74169ecd877d5011811c58ca9bfb660dd82f3879a473d3ca8df5aa55611) |
| v3.37.5 | 2026-12-24 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `88b0411433680cecaa12afac8e9aeddcf9a005e7daa8199503202903f473ba4e` | [clean (0/66)](https://www.virustotal.com/gui/file/88b0411433680cecaa12afac8e9aeddcf9a005e7daa8199503202903f473ba4e) |
| v3.37.4 | 2026-12-24 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `4b3350c0e4445b8aa335a852d1b9963e3dc2229cd3c5ea16728521609b38f3f4` | [clean (0/60)](https://www.virustotal.com/gui/file/4b3350c0e4445b8aa335a852d1b9963e3dc2229cd3c5ea16728521609b38f3f4) |
| v3.36.16 | 2026-12-18 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `79d9c96e692100d1a3d4066077abc5e6af0291e3ab3bb13d449b576e5c09269b` | [clean (0/64)](https://www.virustotal.com/gui/file/79d9c96e692100d1a3d4066077abc5e6af0291e3ab3bb13d449b576e5c09269b) |
| v3.36.15 | 2026-12-17 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `7e004ae378222a7d2b4bede46211ad210632356737d63b912f0e830a41e9bc96` | [clean (0/65)](https://www.virustotal.com/gui/file/7e004ae378222a7d2b4bede46211ad210632356737d63b912f0e830a41e9bc96) |
| v3.36.14 | 2026-12-17 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `d91dcd64636e2cf5be8853a1f6ee71d259a8de2fe78348194f359ed5701d7603` | [clean (0/64)](https://www.virustotal.com/gui/file/d91dcd64636e2cf5be8853a1f6ee71d259a8de2fe78348194f359ed5701d7603) |
| v3.36.13 | 2026-12-09 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `2e30e37977b626709693af6f4e36a48cfddc9f23336863b67281d23dd0cdb0fa` | [clean (0/66)](https://www.virustotal.com/gui/file/2e30e37977b626709693af6f4e36a48cfddc9f23336863b67281d23dd0cdb0fa) |
| v3.36.12 | 2026-12-06 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `d494dd9f12d3941790df8afb288b4e7a41a066cb9e802cd9c560a6152f4a9fa4` | [clean (0/65)](https://www.virustotal.com/gui/file/d494dd9f12d3941790df8afb288b4e7a41a066cb9e802cd9c560a6152f4a9fa4) |
| v3.36.11 | 2026-12-06 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `aaf2bbc9d55834e966c42b60d332bbea75da2a53cac90fb54b834ec71f4cd524` | [clean (0/64)](https://www.virustotal.com/gui/file/aaf2bbc9d55834e966c42b60d332bbea75da2a53cac90fb54b834ec71f4cd524) |
| v3.36.10 | 2026-12-05 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `ab9e6e1dfbc21ace927dd4ee3316206c85dfe25f91a000303a69cd9b452ba479` | [clean (0/65)](https://www.virustotal.com/gui/file/ab9e6e1dfbc21ace927dd4ee3316206c85dfe25f91a000303a69cd9b452ba479) |
| v3.36.9 | 2026-12-05 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `dd4dee9fbed22a19c682ab27b167a97db466c39e0c1cf1637b86d163208e0013` | [clean (0/65)](https://www.virustotal.com/gui/file/dd4dee9fbed22a19c682ab27b167a97db466c39e0c1cf1637b86d163208e0013) |
| v3.36.8 | 2026-12-05 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `f54584658ba9780291f3ada08a3ed0c1e0873a162d2f426d71a2de9f6f0a8719` | [clean (0/64)](https://www.virustotal.com/gui/file/f54584658ba9780291f3ada08a3ed0c1e0873a162d2f426d71a2de9f6f0a8719) |
| v3.36.7 | 2026-12-05 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `46e6ee36e608928a1a43b086d209b2c96ac05f7af567ee8d25266264339bf4ab` | [clean (0/64)](https://www.virustotal.com/gui/file/46e6ee36e608928a1a43b086d209b2c96ac05f7af567ee8d25266264339bf4ab) |
| v3.36.6 | 2026-12-05 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `de30041220ddc9541bfe99d55e9043a8bfc9983d1433b0222e9adb0a5aa87f2f` | [clean (0/65)](https://www.virustotal.com/gui/file/de30041220ddc9541bfe99d55e9043a8bfc9983d1433b0222e9adb0a5aa87f2f) |
| v3.36.5 | 2026-12-04 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `bf7967530c29d514699dacfe0f96f5644511fdeea2aea252fe278431ca07ee21` | [clean (0/63)](https://www.virustotal.com/gui/file/bf7967530c29d514699dacfe0f96f5644511fdeea2aea252fe278431ca07ee21) |
| v3.36.4 | 2026-12-04 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `9bde5926581c27a957cda14382d9bb4e7fd82e4e40ba740e915f7ef2a432ed36` | [clean (0/63)](https://www.virustotal.com/gui/file/9bde5926581c27a957cda14382d9bb4e7fd82e4e40ba740e915f7ef2a432ed36) |
| v3.36.3 | 2026-12-04 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `300902bef0d7b2a4d3fa6a571a580dacddb1c24359f1ab619df5dfa40fcfe96f` | [clean (0/61)](https://www.virustotal.com/gui/file/300902bef0d7b2a4d3fa6a571a580dacddb1c24359f1ab619df5dfa40fcfe96f) |
| v3.36.2 | 2026-12-04 | `SHA256:yPjVJsj44hWUmyat2yz7y14BzkL3I3O2QvapnfslM1M` (pa3-release) | `7fb8818d62abc7f0ac7b1ed7ff2adaf7296b62efaff2e227e35069cce8c7aeaa` | [clean (0/65)](https://www.virustotal.com/gui/file/7fb8818d62abc7f0ac7b1ed7ff2adaf7296b62efaff2e227e35069cce8c7aeaa) |
<!-- /releases -->
