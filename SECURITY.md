# Security

## Reporting a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/minitap-ai/sandboxplease-sdks/security/advisories/new)
or email **security@sandboxplease.com**. Include affected versions and steps to reproduce, and redact keys and customer data.
Give maintainers time to coordinate a fix before public disclosure.

We answer within 2 business days, keep you posted until it is fixed, and credit you in the release notes if you wish.

In scope: these SDKs (`sandboxplease` on npm and PyPI), the MCP bridge in `mcp/`, and the SandboxPlease API they call
(`api.sandboxplease.com`). Never test against other people's accounts or sandboxes, and never run a denial of service.

## Supported versions

Fixes land in the latest release. Upgrade to it to get them.

## Handling your API key

- The SDKs read `SANDBOXPLEASE_API_KEY` from the environment; keep it out of source code and logs.
- A key leaked? Delete it at https://sandboxplease.com/settings/keys, then create a new one.
- Give agents their own key, with a spending limit and a key policy
  ([key policies](https://sandboxplease.com/docs/key-policies)).
