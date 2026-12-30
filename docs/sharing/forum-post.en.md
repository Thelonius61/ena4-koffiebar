<!-- ENA4 koffiebar | versie: automatisch-v4.4-public.1 | publicatieconcept: 2 -->
# ENA4 Coffee Bar — local web control for JURA ENA 4 EA, running in Docker

**AI disclosure:** This project was developed with substantial assistance from OpenAI Codex/ChatGPT. This announcement was also drafted with AI assistance. The hardware confirmations below come from my own use of the machine.

Hi everyone,

I've built a small open-source web interface for my JURA ENA 4 EA with the original Wi-Fi Connect module. It runs locally on my Synology NAS in Docker and uses the excellent [jura-connect](https://github.com/makefu/jura-connect) Python library.

This is a standalone web app: Home Assistant is not required, and it is not currently a Home Assistant integration. I'm sharing it here because there is already interest in local Jura control.

**What it does**

- Brew espresso, coffee, double espresso and double coffee.
- Adjust water quantity and temperature presets; adjust strength for single drinks. For doubles, water is configured per preparation and the two preparations run sequentially.
- Save favourite drinks and recipes in the browser.
- Read machine status, preparation counters and maintenance indicators automatically, using a single connection for each complete refresh.
- Start the cleaning programme after a separate preparation and confirmation step. Subsequent cleaning steps are completed at the machine.

Single and double preparations, combined data reads and cleaning start have been confirmed on my ENA 4 EA. This does not establish compatibility with every setting or other models. A full cleaning cycle with subsequent counter changes has not yet been confirmed in the project's test record.

The UI is currently in Dutch. The source includes Docker Compose setup instructions and 65 automated tests. The licence is MIT.

**Current limitations:** no hot water, cold extraction, temperatures in degrees, remote brew stop or power control. The supplied Compose configuration targets linux/amd64; other machines, ARM and Wi-Fi Connect V2 have not been verified. This is an independent hobby project, not an official JURA or J.O.E. product.

It is intended for a trusted local network. Close J.O.E. and other Jura clients while using it, and stay at the machine when starting a drink or cleaning. Do not expose the machine-control website directly to the internet.

Source and installation instructions: https://github.com/Thelonius61/ena4-koffiebar


Feedback from other ENA 4 EA owners is welcome, especially installation reports and suggestions for the interface. Please leave credentials, PINs and machine pairing data out of reports.
