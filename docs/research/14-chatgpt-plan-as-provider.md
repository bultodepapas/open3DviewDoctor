# 14. A ChatGPT subscription in place of an API key

**Date:** 2026-12-27. **Question (the owner's):** can the tool use a person's ChatGPT subscription for its AI agent, as an alternative to an OpenAI API key? **Status:** read from OpenAI's documentation on that day through a fetch tool that summarises long pages; the pages carry no dates and describe a preview. Nothing here was run. Check each detail against the page before building on it.

## Short answer

Yes, and there is an official way. A ChatGPT subscription does not include the API: the two are billed apart ([help centre](https://help.openai.com/en/articles/9039756-managing-billing-settings-on-chatgpt-and-the-api-platform)). But OpenAI now documents "Sign in with ChatGPT" with **ChatGPT plan usage for open-source and locally hosted apps**: the person signs in once, and the app's requests to the ordinary Responses API are counted against that person's plan.

## Route A: Sign in with ChatGPT, then the Responses API (recommended)

Source: [developers.openai.com/siwc/token-sharing-open-source](https://developers.openai.com/siwc/token-sharing-open-source) and its pages on [sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in), [self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms), [preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) and [models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference).

- **What it grants.** "In addition to identity scopes, your open-source app can request permission to use the user's ChatGPT plan for eligible Responses API requests. This does not grant access to their ChatGPT conversations or other account context."
- **No client secret, no partner key.** A local app registers itself at the first sign-in: the authorize request carries `client_id=dynamic_agent_client`, a stable host identifier (`ext_agent_host_id`) and the app's name; the callback returns the client ID to keep. The dashboard route with review is for "a select group of commercial partners" with a waitlist ([request a client ID](https://developers.openai.com/siwc/request-client-id)); a paid or remotely hosted product has to ask.
- **Flow.** Authorization code with PKCE at `https://auth.openai.com/api/accounts/authorize`, token at `https://auth.openai.com/api/accounts/oauth/token`, a loopback callback on `127.0.0.1`. Scopes: `openid profile email` and, for plan usage, `offline_access resource.invoke chatgpt.tokens.use.direct`, with `resource=https://api.openai.com/v1`. The app refreshes the token itself.
- **A server without a browser.** "A 127.0.0.1 callback reaches the computer running the browser, not the remote VM." The documented way: complete the sign-in on a local computer, copy the protected credential file to the server over SSH, and let the server refresh it. No device-code flow is described for this route.
- **Requests.** `POST https://api.openai.com/v1/responses` with the access token as bearer, `store: false`, `stream: true`. Instructions go in `instructions` or developer messages; system-role items are rejected. Function tools are supported "in namespaces or … through additional_tools input items". Not supported: temperature and similar fields, `previous_response_id` over HTTP, hosted tools, file upload, audio. Models come from `GET /v1/models`. "Do not point it at ChatGPT's backend-api endpoints."
- **Limits.** The plan's own allowance; when it is used up the stream fails with `subscription_sharing_usage_limit_exceeded`. Which plans qualify, and caps per app, are not stated on the pages read.

What this means here: a new kind of provider beside `anthropic`, `openai`, `deepseek` and `openai_compatible`, with its own sign-in instead of a key, a client for the Responses API (the existing one speaks chat completions), and a token that is stored like a key and refreshed. The tool layer, the skills, the output check and the consent per study stay as they are.

## Route B: Codex signed in with the ChatGPT plan, with our tools as an MCP server

Source: [Codex authentication](https://developers.openai.com/codex/auth), [non-interactive mode](https://developers.openai.com/codex/noninteractive), [SDK](https://developers.openai.com/codex/sdk), [app-server](https://developers.openai.com/codex/app-server), [MCP](https://developers.openai.com/codex/mcp), [pricing](https://developers.openai.com/codex/pricing).

- Codex (OpenAI's coding agent) signs in with a ChatGPT plan. On a headless machine: `codex login --device-auth` (beta; must be enabled in the account's security settings), or copy `~/.codex/auth.json` from a machine with a browser. "Treat ~/.codex/auth.json like a password."
- It can be driven by a program: `codex exec --json`, the SDK (TypeScript `@openai/codex-sdk`, Python `openai-codex`), or the `codex app-server` protocol. It takes MCP servers from `config.toml`, with an allow list of tools (`enabled_tools`). The repository already has an MCP adapter (`src/trasluz/tools/mcp.py`).
- Against it: Codex brings its own shell and file tools, and no documented switch turns them off (only a read-only sandbox). OpenAI says "API keys are still the recommended default for automation". And it adds a second agent loop that the application does not control: which skills were sent, the output check and the record of the run would all have to be rebuilt around it.

Route B works today without any registration, so it is the fallback if the dynamic registration of route A does not accept this application.

## Not to be done

Reusing Codex's own client ID to call ChatGPT's private backend, as some community plugins do. OpenAI's page says not to, and it is the kind of access that gets an account closed.

## Open questions before building

1. Does dynamic registration accept a self-hosted application reached through a private network, or only one that runs on the person's own computer? The page for self-hosted VMs suggests the first, by copying the credential.
2. The exact shape of function tools "in namespaces", and whether the plain `tools` list is refused.
3. Which plans qualify, and the size of the allowance for this use.
4. The terms for a later public release: the open-source route is described for open-source and locally hosted apps; a hosted product needs the partner route.

## Found on the way

The Codex pricing page lists the models of a Plus plan as GPT-6.3 Astra, GPT-6.2 Sol and GPT-6 Luna. "Astra 6.3" in the owner's list of agents to compare is therefore an OpenAI model.
