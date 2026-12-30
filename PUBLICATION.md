<!-- ENA4 koffiebar | versie: automatisch-v4.4-public.1 | documentrevisie: 2 -->
# Delen van deze bronversie

Dit pakket is bedoeld om als zelfstandige openbare repository te delen. De privé-installatie is niet gewijzigd. De openbare repository heeft een nieuwe geschiedenis met een algemene auteuridentiteit (`ENA4 koffiebar contributors`). Persoonlijke auteursmetadata uit de privégeschiedenis is niet meegenomen.

## Opgenomen en verwijderd

- Opgenomen: applicatiecode, tests, Docker-configuratie, .env.example, statische mockup, projectafspraken, algemene documentatie en MIT-licentie.
- Niet opgenomen: ingevulde .env, wachtwoorden, koppelingen, databases, logs, lokale Python-omgeving, gespreksspecifieke documenten en de oorspronkelijke Git-geschiedenis.
- Persoonlijke IP-adressen en computerpaden zijn verwijderd. IP-adressen in tests zijn synthetische documentatieadressen; localhost en 0.0.0.0 zijn functionele bind-/testadressen.
- Testtellers en ruwe onderhoudsvoorbeelden zijn vervangen door synthetische waarden. Het profielinitiaal in de interface is vervangen door een koffie-icoon.
- De MIT-copyrightregel gebruikt de algemene aanduiding ENA4 koffiebar contributors, zonder een persoonsnaam of e-mailadres.

## Uitgevoerde controle

- 65 Python-tests geslaagd met jura-connect 0.16.2.
- JavaScript van de toepassing en mockup syntactisch gecontroleerd zonder uitvoering van machinebediening.
- De toepassings-/versieassertie uit het Dockerfile lokaal uitgevoerd.
- De opgenomen tekstbestanden gecontroleerd op persoonlijke adressen/paden, bekende privémachinegegevens, gebruikelijke sleutel-/tokenpatronen en ongewenste runtimebestanden.
- De nieuwe Git-geschiedenis en uiteindelijke archieven gecontroleerd. De ZIP bevat alleen de gecommitte bronbestanden; de Git-bundle bevat uitsluitend de nieuwe openbare geschiedenis.

Dit is een gerichte controle, geen garantie dat ieder denkbaar geheimformaat wordt herkend. Docker is niet beschikbaar in de ontwikkelomgeving; er is geen image gebouwd. Deze openbare kopie is niet op de NAS of echte Jura getest. De beperkingen en eerdere praktische verificatie staan in README.md.

## Publiceren op GitHub

Publiceer de inhoud van deze ZIP of gebruik de bijbehorende openbare Git-bundle. Gebruik niet een oude privé-Git-bundle of privéarchief; die kan persoonlijke documentatie of metadata bevatten.

Bij gebruik van de bundle, vanuit de map waarin die staat:

```sh
git clone ena4-koffiebar-opensource-v4.4-public.1-docs.2.bundle ena4-koffiebar
cd ena4-koffiebar
```

Maak vervolgens een lege openbare repository aan op het eigen GitHub-account. De README en licentie zijn al aanwezig; laat GitHub geen tweede eerste commit aanmaken. Koppel daarna de eigen repository-URL als origin en push main en de release-tag. Voer die publicatiestap zelf uit of geef er afzonderlijk opdracht voor.

Voeg later alleen een screenshot uit de demomodus toe, zonder persoonlijke gegevens. Meld de release als experimenteel. Dubbele bereidingen zijn door de gebruiker op 30 december 2026 op de gebruikte ENA 4 EA bevestigd; dit bewijst geen werking op alle instellingen of modellen.

Er is tijdens het gereedmaken niets naar GitHub of een forum gepubliceerd.

## Bronnen

De opgenomen broncode, tests en configuratie; de oorspronkelijke projectkennis is samengevat zonder persoonlijke installatiegegevens. Externe technische en licentiebronnen staan in README.md en THIRD_PARTY_NOTICES.md.
