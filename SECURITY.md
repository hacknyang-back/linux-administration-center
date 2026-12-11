# Security Policy / 보안 정책

## Supported versions / 지원 버전

| Version | Security fixes |
|---|---|
| 1.0.x (latest release) | yes |
| older | no — please update (`./run.sh update`) |

## Reporting a vulnerability / 취약점 신고

LAC drives root actions on real servers, so please **do not open a public issue** with exploit details.

- Use GitHub's **"Report a vulnerability"** button on the repository's *Security* tab (private advisory).
- If that button is not available, open a public issue titled `security contact request` **without any details**, and we will arrange a private channel.

Please include: affected version (`./run.sh version`), what an attacker needs (login? network position? local account?), steps to reproduce on a test VM, and the impact. Do not test against servers you do not own.

LAC 는 실제 서버의 root 작업을 다루므로 공격 방법이 담긴 공개 이슈는 올리지 마세요. 저장소 *Security* 탭의 **Report a vulnerability**(비공개 신고)를 사용하고, 사용할 수 없으면 세부 내용 없이 `security contact request` 이슈만 남겨 주세요.

## What we publish / 공개 범위

Security test results, fixed findings (summary), residual risks and untested areas are in [docs/SECURITY_AND_TRUST.md](docs/SECURITY_AND_TRUST.md) and on the in-app **Security & Trust** page. These are the results of the project's own testing, **not a certification**.
