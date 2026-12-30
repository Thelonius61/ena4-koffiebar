<!-- ENA4 koffiebar | versie: automatisch-v4.4-public.1 -->
# Installeren met Container Manager / Docker Compose

Deze configuratie gebruikt linux/amd64, Python 3.13 en jura-connect 0.16.2. Controleer of de eigen NAS dit ondersteunt. Er is geen persoonlijk IP-adres of ingevuld `.env` meegeleverd.

## Nieuwe installatie

1. Installeer Container Manager via Package Center, als het voor het eigen NAS-model beschikbaar is.
2. Kopieer de projectmap naar een zelfgekozen map op de NAS, bijvoorbeeld de gedeelde map `docker/ena4-web`.
3. Kopieer `.env.example` naar `.env`. Vervang de placeholder door het exacte adres waarmee je de website opent, zoals `http://NAS_IP:8765`. `NAS_IP` moet het eigen echte serveradres worden. Gebruik niet het DSM-beheeradres op poort 5000/5001.
4. Maak in Container Manager een project aan met de projectmap en het bestaande `docker-compose.yml`. Laat bouwen en starten. Een Web Station-portaal is niet nodig.
5. Open de terminal van de draaiende container en bekijk het eenmalig gegenereerde webwachtwoord:

```sh
cat /data/web-password
```

Open het ingevulde webadres en meld aan als `ena4` met dat wachtwoord. Het is geen DSM-wachtwoord en geen Jura-pincode. Het wachtwoord staat alleen in het eigen gegevensvolume; deel het niet.

6. Stop andere Jura-bedieningsapps. Zet de machine aan en koppel vanuit dezelfde containerterminal:

```sh
jura-connect pair JURA_IP --name ENA4 --machine-type EF1013
```

Vervang `JURA_IP` door het eigen machineadres en bevestig het koppelverzoek op de Jura. Bij een ingestelde machinepincode: volg de documentatie van jura-connect. De app verwacht de koppelnaam `ENA4` en het profiel `EF1013`.

7. Vernieuw de pagina. Controleer eerst zonder een bereiding te starten of status en tellers automatisch verschijnen. De voettekst moet automatisch-v4.4-public.1 melden.

De container moet de machine op TCP-poort 51515 kunnen bereiken. Voor de browser moet de server op poort 8765 bereikbaar zijn. Een standaard bridge-netwerk volstaat doorgaans; privileged-modus is niet nodig. Configureer eventuele firewallregels voor het eigen netwerk.

## Docker Compose via terminal

Vanuit de projectmap, nadat `.env` is ingevuld:

```sh
docker compose up -d --build
docker compose exec ena4 cat /data/web-password
docker compose exec ena4 jura-connect pair JURA_IP --name ENA4 --machine-type EF1013
```

Vervang ook hier `JURA_IP`. Container Manager en deze opdrachten zijn alternatieven; beide hoeven niet uitgevoerd te worden. Afhankelijk van de lokale Docker-inrichting kunnen beheerdersrechten nodig zijn.

## Gegevens en updates behouden

Het benoemde volume `ena4_data` is gekoppeld aan `/data` en bewaart de webinlog, koppeling en opdrachtenregistratie. Docker kan de projectnaam als voorvoegsel toevoegen. Dit volume is geen gewone map tussen de bronbestanden. Favorieten en receptkeuzes staan in browseropslag.

Maak een privéback-up van het gegevensvolume. Behoud bij updates dezelfde projectnaam, `.env`, poorten en volumekoppeling. Vervang de bronbestanden, pas de imagetag aan als de release verandert en bouw opnieuw. Controleer na opnieuw starten de serverversie in de voettekst. Verwijder hiervoor geen project of gegevensvolume; gebruik geen `docker compose down -v` als de gegevens behouden moeten blijven.

Bij de melding `Container undefined does not exist` heeft het stoppen en starten van het pakket Container Manager via Package Center in een eerdere installatie geholpen. Dit is een praktijkwaarneming, geen bewezen algemene oplossing. Houd rekening met andere containers op dezelfde NAS voordat je het pakket herstart. Wis geen gegevens als proef.

De meegeleverde configuratie heeft authenticatie en controle van de exacte webherkomst. Over HTTP is het wachtwoord niet versleuteld; gebruik voor versleuteling een eigen HTTPS-reverse-proxy. Zet `ENA4_PUBLIC_ORIGIN` dan op het overeenkomstige HTTPS-adres. Geen rechtstreekse internetpublicatie van de machinebediening.

`/healthz` controleert alleen de webserver en opent geen machineverbinding.

## Bronnen

- [Synology Container Manager](https://www.synology.com/en-global/dsm/packages/ContainerManager)
- [Synology: projecten](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project)
- [Docker Compose: netwerken](https://docs.docker.com/compose/how-tos/networking/)
- [Officieel Python-image](https://hub.docker.com/_/python)
- [jura-connect](https://github.com/makefu/jura-connect)
- Meegeleverde Dockerfile, Compose-configuratie en servercode.
