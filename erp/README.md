# DM: aplicația

Aplicație web cu Python (Django), PostgreSQL și React.

- **[Arhitectura](../docs/arhitectura.md):** regulile de organizare a codului.

## De verificat cu contabilitatea

- Costul FIFO nu a fost încă comparat cu TN pe date reale. Rotunjirea pe loturi se calculează din valoarea inițială
  a lotului, iar ultima cantitate ia restul.
- Formularele de tipărire nu au fost verificate de contabilitate; cerințele legale se confirmă înainte de folosire.
- Documentele și extrasele bancare pleacă în baza 1C activă doar după confirmarea contabilului.

## Print

Un singur motor (`backend/printing`) tipărește toate documentele, în română, rusă și engleză, cu sumă în litere.
Un tip nou de document primește doar un titlu în `printing/labels.py`. PDF-ul se salvează din fereastra de tipărire.
Formularele nu au fost verificate de contabilitate; cerințele legale se confirmă înainte de folosire.

## e-Factura

Fluxul este semi-automatizat: aplicația trimite factura nesemnată, iar semnarea se face în portalul SFS.
Trimiterea are loc doar la apăsarea butonului. Fără `EFACTURA_URL`, `EFACTURA_USERNAME` și `EFACTURA_PASSWORD`
pe server, aplicația nu trimite nimic. Administratorul le completează în Service > Acces e-Factura, iar parola nu se mai afișează. Clientul se identifică prin User-Agent DM-ERP/1.0 (DemoTrade SRL), conform acordului cu SFS. Service > e-Factura trimise aduce stările și refuzurile, iar Parteneri la SFS compară partenerii și completează doar câmpurile goale. În e-Factura primite se văd și facturile de semnat. Pe serviciul real au fost verificate citirile: stări, liste, contribuabili, PDF, QR și jurnal; trimiterea facturilor și atașamentele au fost testate doar cu un server SFS simulat.

Semnarea automată cu certificat calificat, anularea din aplicație și facturile de corecție nu sunt implementate.

## Pornire pentru dezvoltare (Windows)

Fără `DATABASE_URL`, aplicația folosește SQLite, doar pentru dezvoltare.

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py seed_demo
.venv/Scripts/python manage.py createsuperuser
```

```bash
cd frontend
npm install
npm run build
```

```bash
cd backend
.venv/Scripts/python manage.py runserver
```

Aplicația se deschide la `http://127.0.0.1:8000`.

## Verificări

```bash
cd backend
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m pytest -q
```

```bash
cd frontend
npm run lint
npm test
```

`deploy/publish.ps1` rulează toate verificările și construiește pachetul semnat doar dacă trec.

La fiecare `push` și la fiecare pull request, GitHub rulează aceleași verificări (`.github/workflows/verificari.yml`).

## Lucrul în echipă

- `main` e mereu versiunea care se poate instala. Orice schimbare se face pe o ramură și intră prin pull request,
  după ce trec verificările.
- În depozit nu intră niciodată: `.env`, parole, chei, baze de date, extrase bancare reale, pachete din `releases/`.
- Pachetul pentru server îl construiește doar cine are cheia de semnare (`deploy/publish.ps1`); cheia nu e în depozit.
- Tot ce scrie în 1C se încearcă întâi pe copia bazei. Baza activă se folosește doar cu acordul contabilului.

## Cum adaugi un modul

1. Creează o aplicație Django în `backend`, de exemplu `transfers`, și adaug-o în `INSTALLED_APPS` din `config/settings.py`.
2. Scrie un handler pentru noul tip de document:

```python
from documents.registry import DocumentHandler, register

@register
class TransferHandler(DocumentHandler):
    code = "transfer"
    title = "Transfer"
    prefix = "TRF"

    def validate(self, doc): ...
    def post(self, doc): ...
    def unpost(self, doc): ...
```

3. Importă handlerul în `AppConfig.ready()`, ca în `sales/apps.py`.

Nucleul se ocupă de stări, numerotare, perioade închise, audit și API. Tipul nou apare automat în meniu.
Scrie întâi testele, ca în `backend/tests`.
