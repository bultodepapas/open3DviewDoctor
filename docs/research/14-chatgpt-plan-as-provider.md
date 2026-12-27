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

## Verified on 2026-12-27

The pages were read again, this time their full text: every page has a Markdown version under its address with `.md` at the end, so nothing below comes from a summary. Read: the overview, sign-in, profiles-and-sessions, models-and-inference, preview-limitations, self-hosted-vms, errors-and-recovery, token-reference, codex-app-server (all below `siwc/token-sharing-open-source`), [ui-ux-guidelines](https://developers.openai.com/siwc/ui-ux-guidelines), [website](https://developers.openai.com/siwc/website), the quickstart, the [function calling](https://developers.openai.com/api/docs/guides/function-calling) and [reasoning](https://developers.openai.com/api/docs/guides/reasoning) guides, the API reference of the Responses API, and the public discovery document of `auth.openai.com`. **Nothing was tried with an account.**

What the report says of route A holds. The points that the code depends on:

- **Registration.** "`dynamic_agent_client` is the first-time registration entrypoint, not the client ID to save or use for token exchange. This direct flow needs neither a client secret nor a partner API key." The name goes into `agent_name_hint`, "used consistently across installations".
- **Callback.** "Use an HTTP loopback callback on `127.0.0.1` from initial registration onward […] only the port may vary." "Do not substitute with `localhost`."
- **Permission.** "Check the token response's granted scopes for `chatgpt.tokens.use.direct` before proceeding to inference. A valid ID token alone does not authorize ChatGPT plan usage." To ask again after a refusal, "the existing OAuth `prompt=consent` mechanism remains supported".
- **ID token.** "Verify its signature against OpenAI's published JWKS. Check the issuer, audience against the issued client ID, expiration, and the nonce." The discovery document names RS256 only.
- **Tokens.** "Access tokens are valid for one hour"; "Refresh tokens are valid for 30 days. Each successful refresh returns a replacement refresh token with a fresh 30-day lifetime." "Serialize refreshes for the same session so two processes do not race a rotating token."
- **Another machine.** "Complete OAuth locally with the same tool/client for the same user and workspace you will use on the VM", then "Transfer the selected registration's protected credential file to the tool's documented VM path over a secure channel such as SSH." "Let the VM own later refreshes."
- **Requests.** "Set `store: false` and `stream: true`. Send `input` as an array containing the context needed for each request." The unsupported fields include `max_output_tokens`, `metadata`, `temperature`, `top_p`, `truncation` and `user`; `previous_response_id` is to be left out over HTTP.
- **Models.** The list has the form `models[]` with `slug`, `display_name` and `visibility`, unlike the ordinary list of the API; the example "keeps models intended for display (`visibility: "list"`) and preserves the server's ordering".
- **Wording.** The approved labels are "Continue with ChatGPT" and "Sign in with ChatGPT". A notice at the first sign-in, "Using ChatGPT plan" beside the message field, and "Manage usage", linked to `https://chatgpt.com/settings/usage`, also as the main action at a usage limit.

**Correction, 2026-12-27.** The report says that the plans that qualify and the limits per application are not stated. They are, in part, on pages it did not read. The quickstart: "Eligible ChatGPT Plus and Pro users can use their ChatGPT plan for AI requests", and "ChatGPT plan usage is available to all open-source partners and selected private clients". Accounts and sessions: "For ChatGPT Plus users, the five-hour usage limit is shared across all apps […] The five-hour usage limit does not apply for Pro users"; the person can set a weekly limit of 10% to 100% for each application.

Answers to the open questions above:

1. **Reached through a private network:** yes, by the page for self-hosted VMs, if the sign-in is made on the person's own computer and the credential is moved. The overview limits the route to "open-source and locally hosted apps".
2. **Function tools:** "Group function/custom tools in namespaces or supply them through `additional_tools` input items." The object is in the function calling guide: `{"type": "namespace", "name", "description", "tools": [function, …]}`, and a call then names its `namespace`. Whether a plain list is refused is still not said.
3. **Plans:** see the correction. The size of the allowance is not stated.

Still not stated anywhere that was read: what OpenAI may do with the content of these requests (training, retention) beyond `store: false`; the error shape of the token endpoint; the meaning and form of `earliest_refresh_at` in the token response; whether the settings page of a remote application may take the callback address pasted by the person. The last one is described nowhere, and the page for remote machines prescribes another way, so it was not built.

**Added on 2026-12-27, later the same day.** The full text of the pages was fetched once more and is unchanged. The public discovery document lists the grants `authorization_code` and `refresh_token` and no device endpoint. So there is still no documented way to finish a sign-in on a machine other than the one with the browser, and nothing that forbids it. At the owner's request the pasted callback address was built all the same, for the settings page; the documented way, the command, stays beside it ([agent.md](../agent.md#a-chatgpt-plan-in-place-of-a-key)). Whether OpenAI accepts it is not known until an account tries it.
