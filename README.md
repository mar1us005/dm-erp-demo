# DM ERP: gestiune comercială pentru o firmă de distribuție IT

> **Proiect demonstrativ.** Codul provine dintr-o aplicație folosită zilnic într-o firmă reală. Datele firmei, ale
> clienților, adresele de rețea, conturile bancare și materialele interne au fost scoase sau înlocuite cu date de test.

Aplicație web de tip ERP pentru o firmă care importă și distribuie componente IT către clienți B2B. A înlocuit un
sistem vechi (Delphi + Firebird) și lucrează alături de 1C 7.7, care rămâne pentru contabilitate.

**Stack:** Python 3.13 · Django 5 · Django REST Framework · PostgreSQL · React · Vite · Vitest · pytest · Caddy (HTTPS) · PowerShell (instalare pe Windows Server)

## Ce face

- **Stoc pe serii și loturi FIFO:** intrări, ieșiri, transferuri între depozite, inventariere, rezervări cu termen,
  asamblarea și dezasamblarea calculatoarelor din componente, cost pe fiecare serie și reevaluarea costului.
- **Vânzări:** ofertă → cont de plată → rezervare → factură → certificat de garanție, cu grile de preț (Retail, B2B,
  Dealer) și prețuri propuse din piață pe baza prețurilor concurenților.
- **Bani:** case și conturi în mai multe valute (MDL, EUR, USD), încasări, plăți, datorii și avansuri pe client,
  cursuri BNM zilnice.
- **Integrări:** e-Factura (SFS), extrase bancare maib business prin API, sincronizare bidirecțională cu 1C 7.7 prin OLE.
- **Rapoarte de decizie:** rentabilitate, profit și pierdere pe lună, vechimea stocului, registrul seriilor,
  datorii pe vechime, bonusurile vânzătorilor, pagină de start cu grafice pentru fiecare rol.
- **Securitate:** roluri (administrator, contabil, director, vânzător, depozit) verificate pe server, verificare în doi
  pași (TOTP), sesiuni pe dispozitiv, blocare după încercări greșite, jurnal de modificări.
- **Livrare:** pachete de actualizare semnate criptografic, instalare cu revenire automată, copii zilnice ale bazei
  cu restaurare de verificare, instalator Windows pentru calculatoarele din rețea.

## În cifre

- ~44.000 de rânduri Python și ~25.000 de rânduri JavaScript/React
- **1.292 de teste backend** (pytest) și **399 de teste frontend** (Vitest), rulate automat la fiecare push (GitHub Actions)
- 25+ module Django, fiecare cu logica în `services.py`, separată de stratul HTTP

## Structura

| Dosar | Conține |
|---|---|
| [`erp/backend`](erp/backend) | serverul Django: un modul pe domeniu (`stock`, `sales`, `cash`, `bank`, `efactura`, `sync1c`, `insights` …) |
| [`erp/frontend`](erp/frontend) | interfața React, organizată pe funcționalități (`features/`) |
| [`erp/deploy`](erp/deploy) | scripturi PowerShell de instalare, actualizare, backup și HTTPS |
| [`docs/arhitectura.md`](docs/arhitectura.md) | regulile de organizare a codului |

## Pornire locală

Fără `DATABASE_URL`, aplicația folosește SQLite (doar pentru dezvoltare).

```bash
cd erp/backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # pe Linux/macOS: .venv/bin/python
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py seed_demo
.venv/Scripts/python manage.py createsuperuser

cd ../frontend
npm install
npm run build

cd ../backend
.venv/Scripts/python manage.py runserver
```

Aplicația se deschide la `http://127.0.0.1:8000`.

Testele: `python -m pytest -q` în `erp/backend`, `npm test` în `erp/frontend`.

## Cum am lucrat

Am pornit de la procesele firmei: am discutat cu oamenii care folosesc programul, am descris fiecare flux (intrarea
mărfii, vânzarea, banca, inventarul) și l-am transformat în module și teste. Codul a fost scris cu ajutorul
instrumentelor AI (Claude Code, Cursor, Codex), iar eu am stabilit cerințele, arhitectura și datele, am verificat și
corectat codul generat și am dus aplicația până în utilizare zilnică.

---

**English summary:** DM ERP is a Django + React ERP for an IT distribution company: serial-number and FIFO stock,
multi-currency cash and bank, sales pipeline, e-Invoice and bank API integrations, two-way sync with 1C 7.7,
decision reports and signed self-updating deployments. ~70k lines of code, 1,690+ automated tests.
This is a sanitized showcase copy: all company, client and infrastructure data was removed or replaced with test data.

Autor: **Dicusară Marius**
