<!-- ENA4 koffiebar | versie: automatisch-v4.4-public.1 | publicatieconcept: 1 -->
# ENA4 Coffee Bar — first public source release

Independent local web control for a JURA ENA 4 EA with the original Wi-Fi Connect module, based on jura-connect 0.16.2 and profile EF1013. Dutch interface; standalone Python server and Docker Compose configuration; MIT licence.

Developed with substantial assistance from OpenAI Codex/ChatGPT. Hardware confirmations were supplied by the machine owner.

## Included

- Espresso, coffee and native double preparations with an explicit confirmation before starting.
- Water quantity, temperature presets and strength for single drinks; favourites and recipes in browser storage.
- Automatic status, preparation-counter and maintenance refresh in one machine connection.
- Cleaning start with preparation checks; subsequent steps remain on the machine.
- Persistent request identifiers and protection against duplicate starts. Uncertain actions are not automatically repeated.
- General installation documentation, synthetic test data and a new sanitized Git history.

## Verification

The owner has confirmed single and double preparations, combined reads and cleaning start on an ENA 4 EA. These results do not cover every setting or other models. Full cleaning completion and subsequent counter changes remain unconfirmed in the project's test record.

The sanitized source passed 65 offline Python tests. The Docker application's version assertion and JavaScript syntax were checked locally. Docker was unavailable in the development environment, so no image build was performed there. The sanitized distribution itself has not been separately deployed to a NAS.

## Installation and limitations

See README.md and SYNOLOGY.md. Copy .env.example to .env, set the exact server origin, and pair your own machine as ENA4 with profile EF1013. No credentials or personal configuration are provided.

The Compose configuration targets linux/amd64. ARM, other models and Wi-Fi Connect V2 are unverified. No hot water, cold extraction, exact temperature in degrees, firmware updates, remote stop or power control are implemented. Use a trusted local network, close other Jura clients, and remain at the machine for physical operations.

No screenshot is included in this draft; an image should only be attached after a successful demo capture.
