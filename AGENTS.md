<!-- ENA4 koffiebar | versie: automatisch-v4.4-public.1 | documentrevisie: 2 -->
# Projectafspraken — openbare ENA4-koffiebar

## Ontwikkeling

- Werk in Git. Controleer status en bestaande wijzigingen voordat je code aanpast; behoud gebruikerswijzigingen.
- Deze repository begint bij een geschoonde publicatiekopie. De oorspronkelijke privégeschiedenis is bewust niet geïmporteerd. Doe geen uitspraken over historische commits die hier niet bestaan.
- Houd versieheaders, APP_VERSION, UI_VERSION, Docker-label en Compose-imagetag gelijk bij een release.
- Maak voor functionele UI-wijzigingen eerst een mockup. Tijdens ontwikkelen worden geen echte koffie- of reinigingsopdrachten verstuurd.
- Commit geen .env, pincodes, koppelingen, wachtwoorden, logs of databases. Gebruik synthetische testgegevens en documentatievoorbeelden.
- Verifieer relevante aannames. Leg bewezen oplossingen en regressietests vast. Onderscheid offline tests, Docker-builds en echte hardwareproeven.

## Technische invarianten

- Ondersteunde doelconfiguratie: ENA 4 EA, originele Wi-Fi Connect, profiel EF1013, jura-connect 0.16.2. Geen brede compatibiliteit claimen.
- Controller.snapshot gebruikt exact één JuraSession: verbinden → status → bereidingstellers → onderhoudspercentages → onderhoudstellers → sluiten. Alle verversroutes gebruiken /api/snapshot. Bewaak dit met de bestaande regressietests.
- Gebruik in de browser crypto.getRandomValues voor opdrachtnummers: crypto.randomUUID is niet op alle HTTP-origins beschikbaar.
- Neem echte machinetellers over; tel lokaal niets bij en reset geen onderhoudstellers. Percentage 255 is geen normaal percentage; de betekenis van coffee_rinse 65535 is niet bevestigd.
- Dubbele producten zijn native 2x_espresso (0x31) en 2x_coffee (0x36), één opdracht. Water is per bereiding, 15–240 ml in stappen van 5; strength moet null zijn. Alleen de eindmelding voor hetzelfde dubbele product telt als voltooiing. Verstuur bij onzekerheid geen nieuwe opdracht.
- De gebruiker heeft op 30 december 2026 bevestigd dat dubbele bereidingen die ochtend op de machine werken. Claim daarmee geen verificatie van alle instellingen of andere modellen. Enkele koffie en reinigingsstart zijn in de eerdere privéversie bevestigd; volledige reinigingsafronding niet. Zie README.md.
- Reiniging start alleen process_runner("cleaning").start(). Geen automatische tabletbevestigingen, vervolgstappen, afbreekopdrachten of tellerreset.
- Behoud blijvende opdrachtnummers, registratie vóór verzending, vergrendeling, cooldown en bescherming tegen dubbele uitvoering.
- Behoud authenticatie, exacte Host/Origin-controle en sessietoken. De healthcheck opent geen Jura-verbinding.
- Behoud projectconfiguratie en gegevensvolume bij updates. Verwijderen is geen standaard foutoplossing.

## Controle

Voer `python -m unittest discover -s tests -q` uit in een omgeving met de vastgezette afhankelijkheid. Controleer ook de versieassertie uit het Dockerfile. Tests gebruiken geen echte machine; claim geen hardware- of Docker-buildtest als die niet is uitgevoerd.
