<!-- ENA4 koffiebar | versie: automatisch-v4.4-public.1 | documentrevisie: 3 -->
# ENA4 koffiebar

Onafhankelijke lokale webbediening voor een JURA ENA 4 EA met originele Wi-Fi Connect en machineprofiel EF1013. Nederlandstalige interface, Python-server en Docker Compose-configuratie. Geen officieel JURA-product en geen onderdeel van J.O.E.

Dit is een experimentele eerste openbare bronversie, gebaseerd op de werkende privéversie automatisch-v4.4. De publicatiekopie bevat algemene installatievoorbeelden en een nieuwe Git-geschiedenis. Er staan geen koppelingen of persoonlijke configuratiebestanden in het pakket.

Het project is ontwikkeld met aanzienlijke hulp van OpenAI Codex/ChatGPT. De praktische bevestigingen komen van de eigenaar van de machine.

## Functies

- Espresso en koffie met hoeveelheid, sterkte en temperatuurstand.
- Dubbele espresso en dubbele koffie via één native dubbelopdracht. Het volume geldt per bereiding; de bevestiging toont ook het ingestelde totaal. Het profiel biedt hiervoor geen aparte sterkteparameter.
- Favorieten en receptkeuzes in de browser.
- Status, bereidingstellers en onderhoudswaarden automatisch lezen bij openen en ongeveer iedere minuut zolang de pagina zichtbaar is. Alle gegevens worden binnen één machineverbinding opgehaald.
- Automatisch echte tellers verversen na een bevestigde voltooide bereiding. De website telt zelf niets bij.
- Reinigingsprogramma starten na voorbereiding en bevestiging; de vervolgstappen blijven op de machine.
- Blijvende registratie van opdrachtnummers om dubbele startverzoeken te herkennen. Een onzekere uitkomst wordt niet automatisch opnieuw verstuurd.

Standaardrecepten zijn keuzes van deze webapp: koffie 70 ml/middel/normaal; espresso 40 ml/middel/hoog; dubbel 2 × 70 ml/normaal en 2 × 40 ml/hoog. De app slaat deze niet als machinedefault op. Heet water, koude extractie, temperatuur in graden, firmware-updates en op afstand stoppen zijn niet beschikbaar.

## Getest en nog te verifiëren

Op een ENA 4 EA zijn vanuit de eerdere privéversie espresso, koffie op 70 ml/middel/normaal, gecombineerde uitlezing en het starten van reiniging praktisch bevestigd. De hoeveelheid is niet gekalibreerd gemeten. Een volledig afgeronde reinigingscyclus met gewijzigde onderhoudstellers is niet bevestigd.

De gebruiker heeft op 30 december 2026 bevestigd dat dubbele bereidingen die ochtend op de machine zijn getest en werken. Dit is een praktijkbevestiging voor de gebruikte ENA 4 EA, geen verificatie van iedere instelling of andere modellen. De machine voert de twee bereidingen na elkaar uit. Eén eindmelding voor een enkele koffie bewijst geen voltooide dubbele bereiding.

De openbare kopie heeft dezelfde bedieningslogica. Installatie op andere machines, Wi-Fi Connect V2 en ARM-systemen zijn niet geverifieerd. De Compose-configuratie richt zich op linux/amd64. Een Docker-build is in de ontwikkelomgeving niet uitgevoerd: Docker was daar niet beschikbaar.

## Installatie

Zie [SYNOLOGY.md](SYNOLOGY.md) voor Container Manager of Docker Compose. Maak zelf een `.env` aan op basis van `.env.example` en koppel je eigen machine onder de naam `ENA4` met profiel `EF1013`.

Voor lokaal gebruik met Python 3.13, vanuit deze map:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.txt
.venv/bin/jura-connect pair JURA_IP --name ENA4 --machine-type EF1013
.venv/bin/python server.py
```

Vervang `JURA_IP` door het eigen machineadres en bevestig het koppelverzoek op de machine. Open daarna http://127.0.0.1:8765. Op Windows staan de uitvoerbare bestanden in `.venv\Scripts` in plaats van `.venv/bin`; Windows is niet afzonderlijk getest. Op macOS kan na installatie ook `start.command` worden gebruikt.

Een demo zonder machineverbinding:

```sh
.venv/bin/python server.py --demo
```

De standaard lokale server bindt alleen aan localhost. Voor netwerkgebruik zijn authenticatie en een exact toegestaan webadres vereist; de Docker-configuratie stelt dit in. De vaste gebruikersnaam voor webauthenticatie is `ena4`; dit is een toepassingsaccount, geen NAS-account.

## Bediening en beperkingen

Zet de machine aan en sluit andere bedieningsapps zoals J.O.E. af. Laat maar één bedieningsclient tegelijk verbinding maken. Iedere bereiding vraagt een afzonderlijke bevestiging. Starten van de server zet geen koffie en begint geen reiniging.

Blijf bij de machine wanneer je een bereiding of reiniging start. Vang het ingestelde volume op. De website kan geen lopende bereiding stoppen; gebruik daarvoor de machinebediening. Een ontbrekend netwerkantwoord bewijst niet dat de machine is gestopt. Volg bij reiniging de aanwijzingen op de machine en in de officiële handleiding.

Gebruik de website op een vertrouwd lokaal netwerk. HTTP Basic Authentication versleutelt het wachtwoord niet. Gebruik voor versleuteling een eigen HTTPS-reverse-proxy met overeenkomstige `ENA4_PUBLIC_ORIGIN`. Publiceer de bediening niet rechtstreeks via een routerpoort op internet.

## Tests en ontwikkeling

```sh
.venv/bin/python -m unittest discover -s tests -q
```

De tests gebruiken nagebootste clients en synthetische tellerwaarden; ze bedienen geen machine. Ze bewaken onder andere één verbinding voor een snapshot, HTTP-compatibele opdrachtnummers, authenticatie, invoercontrole, bescherming tegen dubbele uitvoering en herkenning van native dubbele eindmeldingen. De statische mockup in `mockups/` bedient evenmin een machine.

Lees [AGENTS.md](AGENTS.md) voor de technische invarianten en [CHANGELOG.md](CHANGELOG.md) voor deze publicatieversie. Meld problemen met versie, model en foutmelding, zonder wachtwoorden, pincodes, koppelgegevens, productiedatabases of logs met geheimen.

## Licentie en bronnen

De projectcode wordt gedeeld onder de [MIT-licentie](LICENSE). Afhankelijkheden behouden hun eigen licenties; zie [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

- [jura-connect](https://github.com/makefu/jura-connect), vastgezet op 0.16.2; de werkelijke profiel- en API-definities in die versie zijn de technische basis.
- [jura-connect CLI-documentatie](https://github.com/makefu/jura-connect/blob/main/docs/CLI.md); de hoofdbranch kan afwijken van de vastgezette versie.
- [Officiële JURA ENA 4-handleiding](https://nl.jura.com/-/media/global/pdf/manuals-global/home/ENA/ENA-4/download_manual_ena4.pdf?la=nl).
- Praktijktests op een ENA 4 EA en de meegeleverde regressietests; beperkingen hierboven.
