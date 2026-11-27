# Security policy

`runlog-lens` is an offline, read-only log analyzer. It does not send data anywhere,
execute log contents, require credentials or open sockets.

## Supported versions

Security fixes are applied to the latest published `0.x` release on `main`.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem. Contact the maintainer
through GitHub at <https://github.com/priyanshkk> with:

- affected version or commit,
- a minimal log or input that reproduces the issue,
- expected vs observed behaviour,
- impact and suggested fix, if known.

You should receive an acknowledgement within a reasonable time. Please allow a fix
to be released before public disclosure.

## Out of scope

- CI systems that log the secret itself before handing the text to this tool.
- Log contents are never executed as code, but extremely large logs can still consume memory; split huge logs before analysis.
- Third-party services linked from badges or documentation.
