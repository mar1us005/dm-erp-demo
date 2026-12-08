# Arhitectura DM


DM este o aplicație web: serverul Django păstrează regulile și datele, iar interfața React doar le afișează.
Regulile contabile și de stoc stau pe server, niciodată în interfață.

## Foldere

```text
dm-erp/
├── docs/                 documentație și materiale de analiză
└── erp/
    ├── backend/          server Django
    ├── frontend/         interfață React
    ├── deploy/           scripturi de publicare și instalare
    └── releases/         pachete generate, în afara codului sursă
```

## Server: `erp/backend`

Fiecare domeniu este o aplicație Django separată, cu propriile modele și servicii.

| Folder | Răspunde de |
|---|---|
| `core` | Firma și excepțiile comune |
| `accounts` | Sesiuni, verificare în doi pași, jurnal de schimbări, trafic |
| `catalog` | Produse, grupe, depozite |
| `partners` | Clienți și furnizori |
| `documents` | Motorul comun de documente și registrul tipurilor |
| `stock` | Loturi FIFO, serii, mișcări de stoc |
| `settlements` | Solduri și fișe de partener |
| `sales`, `purchasing`, `reservations`, `transfers`, `inventory`, `revaluation`, `cash` | Tipurile de documente |
| `bank` | Jurnalul de bancă: extrase, reguli contabile, maib |
| `reconcile` | Contracte și verificarea cu agenții |
| `efactura` | Client SFS, XML, facturi trimise și primite |
| `sync1c` | Schimb cu 1C 7.7, prin fișiere și direct |
| `printing` | Motorul de tipărire |
| `assembly` | Asamblarea și dezasamblarea calculatoarelor |
| `insights` | Rapoarte de decizie: cursuri BNM, serii, vechime, rentabilitate, P&L, bonusuri, pagina de start, flux pentru site, prețurile concurenților |
| `api` | Doar stratul HTTP, cu `views/` pe domenii |
| `config` | Setări și citirea fișierului `.env` |

Regula de lucru:

- `api/views/*` citește cererea și întoarce răspunsul. Logica stă în domeniul respectiv (`services.py` sau module pe temă,
  ca `bank/journal.py`). Fiecare domeniu are fișierul lui în `api/views`.
- `insights` doar citește: un raport nou merge acolo, un flux de lucru cu date proprii primește aplicația lui.
- Legătura cu 1C stă în `sync1c`, oricare ar fi domeniul (`sync1c/bank.py` pentru extrase).
- Testele poartă numele domeniului (`tests/test_bank_rules.py`), nu al etapei în care au fost scrise.
- Un tip nou de document primește un `handlers.py` și se înregistrează în `documents`.
- Secretele stau în `.env`, niciodată în cod.

`serve.py` pornește aplicația, iar `worker.py` pornește agentul pentru 1C.

## Interfață: `erp/frontend/src`

| Folder | Conține |
|---|---|
| `layout/` | Bara de meniu, bara rapidă, spațiul de lucru și `menus.js` |
| `features/<domeniu>/` | Ecranele fiecărui domeniu, cu aceleași nume ca pe server (`bank`, `reconcile`, `sync1c`) |
| `components/` | Piese reutilizate între domenii |
| `hooks/`, `state/` | Citirea listelor și datele comune |
| `lib/` | Apeluri către server și formatare |
| `styles/` | Stiluri pe straturi și pe zone (`bank.css`, `home.css`), încărcate din `index.css` în ordine fixă |

## Meniul

`layout/menus.js` este singurul loc care definește meniul. Regula este:

- **Fișier:** ce e al utilizatorului și al firmei: contul, afișarea, datele firmei.
- **Nomenclatoare:** toate listele de bază, pe grupe: Marfă, Parteneri, Bani, Firma. O listă nouă intră aici, nu într-un alt ecran.
- **Documente** și **Jurnale:** pe aceleași domenii, în aceeași ordine: Cumpărători, Furnizori, Depozit, Casă și bancă.
- **Rapoarte:** tot ce doar se citește, peste domenii.
- **Service:** integrările (bancă, 1C, e-Factura) și administrarea (utilizatori, jurnale de sistem, server).
- **Ferestre:** ce este deschis acum.

Bara rapidă (`layout/QuickBar.jsx`) urmează fluxul de lucru: liste, jurnale, vânzare, depozit, bani, rapoarte.
Butoanele care creează un document au un „+”; celelalte deschid o listă sau un raport.

## Prețuri, TVA și cost

Regula este cea din TN: **totul se scrie și se arată cu TVA inclus.**

- Prețul de pe rândul unui document este cu TVA. Totalul rândului = cantitate × preț, minus reducerea în %; TVA se
  scoate din total (`total × cotă / (100 + cotă)`). Calculul e într-un singur loc: `documents.services.line_sums`
  (server) și `features/documents/lines.js` (interfață).
- Pe rând se păstrează separat valoarea fără TVA (`amount`) și TVA (`vat_amount`): așa pleacă în 1C și în e-Factura,
  care cer prețul fără TVA (`DocumentLine.net_price`). Prețul venit din e-Factura (fără TVA) se trece cu TVA în intrare.
- Lotul ține costul fără TVA (`Lot.cost`, cel trimis în 1C) și coeficientul de TVA (`Lot.vat_factor`: 1,20 la o
  intrare cu 20%). Lotul făcut prin transfer sau retur îl moștenește; produsul asamblat primește coeficientul amestecat
  al componentelor. Tot ce se afișează (stoc, cost mediu, fișa produsului, serii, rentabilitate, bonusuri) folosește
  costul cu TVA: `stock.models.gross_cost()`.
- Rentabilitatea compară vânzarea cu TVA cu costul cu TVA.
- Costul plusului de la inventariere se scrie cu TVA; soldul inițial citit din 1C (fără TVA) e trecut cu TVA.

## Intrarea și ieșirea (fereastra documentului)

Rândurile (`features/documents/TradeLines.jsx`): cod, produs, cantitate, preț, total, TVA, garanție; la ieșire și
reducere % și notă. La intrare, butonul „Ultimul preț de achiziție” din dreapta filelor arată o coloană cu prețul de pe
ultima intrare a produsului. La o vânzare înregistrată apar lotul (intrarea din care a venit marfa), costul și marja.
Antetul stă pe o grilă de șase coloane egale.

- O singură filă lângă rânduri, „Document”: factura furnizorului (fel, serie, număr, dată, „în mână”) la intrare,
  transport, delegație și livrare la factură. Se păstrează în `Document.details`; cheile permise sunt în
  `documents/details.py`.
- Toate acțiunile pe rânduri sunt pe clic dreapta, ca în TN, fără butoane deasupra tabelului: adaugă produse (Insert),
  schimbă produsul (F2), șterge (Ctrl+Delete), mută (Ctrl+↑/↓), golește tabelul, fișa produsului (F6), costul și
  profitul (Alt+F12), preț = cost, cost + profit %, cost + lei, reducere pe tot documentul, ultimul preț de intrare.
- „Preț de vânzare nou” de pe intrare devine prețul produsului la înregistrare.
- Furnizorul (clientul) și produsele se aleg din ferestre de nomenclator, ca în TN (`features/documents/Nomenclator.jsx`):
  grupele în stânga, lista cu coloane în dreapta, căutare în toate coloanele. La produse, dublu clic sau Enter pune
  produsul în coșul de jos, iar „Adaugă în document” (Ctrl+Enter) trece coșul în rânduri. Documentul pornește fără rânduri.
- Contractul propus este cel de bancă; depozitul propus este cel implicit.
- Intrarea (și returul la furnizor) poate fi în valută: prețurile rândurilor sunt în valută, iar sumele, TVA, costul
  și decontarea rămân în lei, la cursul documentului. „Tip curs” alege dintre cursurile zilei din nomenclator (BNM,
  maib, Deghest, dilerii) sau „Manual”; în afară de BNM, cursul ales se păstrează pe document ca valoare fixă
  (`Document.rate_manual`, `details.rate_source`, `documents.services.apply_rate`).
- În ferestrele de alegere, clic dreapta: Alege (Enter), nou (Insert), Modifică (F2). Fișa agentului sau a produsului
  se deschide peste fereastră, cu aceleași câmpuri ca în nomenclator (`features/catalog/ItemDialog.jsx`).

## Seriile și setările contabile ale intrării

- **Verificarea seriilor** (`features/documents/serialChecks.js`, `POST /api/serials/check/`): pe rândul ales se arată
  dacă sunt mai multe serii decât bucăți, serii repetate (și între rânduri), serii care au mai fost în evidență la acest
  produs sau la altul, serii de pe altă ciornă, serii care arată altfel decât restul sau decât cele de până acum ale
  produsului, codul produsului scanat în loc de serie, litere chirilice amestecate cu latine. Coloana „Serii” din tabel
  arată „scrise / bucăți” pe fiecare rând.
- **Costul pe fiecare serie** (`LineSerial.cost`, `features/documents/SerialCosts.jsx`): la intrare, butonul „Cost pe
  fiecare serie” din panoul de serii dă fiecărei bucăți costul ei (marfa second-hand), ca rândul separat pe bucată din
  TN. Se scanează seria, se scrie costul, Enter; din Excel se lipesc două coloane (serie, cost). Seriile fără cost iau
  prețul rândului, iar prețul rândului devine media (`documents.services.apply_serial_costs`), deci suma rândului, cea
  din 1C și e-Factura, rămâne suma costurilor. La înregistrare fiecare cost primește lotul lui
  (`stock.services.receipt_parts`); loturile dau exact suma rândului.
- **Reevaluarea costului** (`revaluation`, rolul de stoc `revalue`), ca „Переоценка себестоимости товара” (tipul 89)
  din TN: seriile scanate (sau o cantitate FIFO, la marfa fără serii) ies din lotul lor și intră într-un lot nou, în
  același depozit, cu costul nou; lotul nou păstrează vechimea și intrarea de la furnizor, iar TVA-ul rămâne cel al
  intrării. Se refac la fel ca transferurile, deci anularea readuce costul vechi. Schimbă doar costul de gestiune din
  DM: nu pleacă în 1C. Doar administratorul o scrie.
- **Cheltuielile pe intrare** (`Document.details["costs"]`, `features/documents/DocumentDetails.jsx` → `ReceiptCosts`):
  transport, vamă sau altă cheltuială, cu agentul și suma în lei, fără TVA. Ca în 1C „Дополнительные расходы на
  приобретение” (folosit de contabil: mereu în ziua intrării, pe 539.3, alt agent decât furnizorul, fără TVA): suma se
  împarte pe rânduri după suma cu TVA, ultimul rând ia restul (`stock.services.receipt_costs`), apoi pe loturile rândului;
  coeficientul de TVA al lotului se ajustează, pentru că cheltuiala nu are TVA. Fiecare rând devine un document automat
  `receipt_cost` (datorie către agent). În 1C, după intrare, pleacă „Дополнительные расходы” legat de ea
  (`onec.post_receipt_costs`, contul din `ONEC_RECEIPT_COST_ACCOUNT`, implicit 539.3), fără dublură la retrimitere
  (legătura „ДокументПоступления” e de tip „orice document”, deci se compară prin `ТекущийДокумент()`).
- **Factura de transport sau de vamă din e-Factura** (`efactura/costs.py`, `features/efactura/IncomingCost.jsx`): se leagă
  de o intrare în ciornă ca rând de cheltuială (suma fără TVA, agentul după codul fiscal, cheia `incoming` în rând).
  Legătura se citește doar din rândurile intrărilor (`linked_receipts`), deci nu poate rămâne nesincronizată; factura
  legată nu mai apare printre cele fără intrare. `costs.hint` marchează în listă (`cost_hint`) facturile fără produse
  recunoscute care par transport sau vamă (cuvinte din rânduri sau furnizor legat înainte, `previous_kinds`); dublu clic
  le deschide direct ca cheltuială. Cheia `incoming` a rândului o pune doar `costs.link` (`details.keep_cost_links`).
- **Certificatul HTTPS** (`core/certcheck.py`, sarcina `https` din `core/tasks.py`, rulată de `worker.py` din oră în
  oră): citește data expirării certificatului arătat de server (adresa din `DJANGO_CSRF_ORIGINS`). Sub 2 ore rămase
  (Caddy reînnoiește la ~4 ore) sau expirat → sarcina eșuează, iar administratorul primește avertizarea la clopoțel
  (`core/notices.py`). Pe 20.11.2026 fișierele din `C:\ERP\caddy\data` rămăseseră fără drepturi și reînnoirea nu a mers.
- **Pagina de start** (`insights/home.py`): rolurile `operator`/`seller` își văd doar munca (`own`), cu blocul „Munca mea”;
  `storekeeper`/`warehouse` sunt rolurile de depozit. „De rezolvat azi” adaugă intrările neplătite furnizorilor la
  termen (`payables_overdue`), contractele care expiră, produsele sub stocul minim și, pentru administrator, sarcinile
  eșuate sau întârziate. „Ultimele documente” cere `?auto=0` (fără documentele automate).
- **Graficele paginii de start** (`insights/home_charts.py` → `summary()["charts"]`, `features/home/charts.jsx`,
  `chartMath.js`): ritmul lunii (cumulat + estimare), banii pe 14 zile (scadențe clienți − furnizori, întârzierile
  separat), vechimea datoriilor și a stocului, marja pe grupe, harta zi × oră (90 de zile, `posted_at`), produse peste
  prețul pieței (din `competitors.summary`), cursul BNM. SVG desenat pe lățimea reală, fără bibliotecă de grafice.
- **Stare și sarcini** (`core/service.status`, `features/service/ServiceStatus.jsx`) e singura pagină de stare: are și
  verificările din `core/health.py` (pentru administrator); Administrare → Stare și sarcini afișează aceeași pagină.
  `tasks.late` marchează o sarcină care n-a rulat de mult peste program. Rândul „Certificatul HTTPS al serverului” vine
  din sarcina `https`; „Autoritatea DM” e certificatul pentru telefoane (valabil ani).
- **Legătura cu serverul** (`lib/connection.js`, `components/ConnectionBanner.jsx`): cererile care nu ajung (rețea,
  502/503/504) pornesc banda „Fără legătură”; DM verifică `/static/dm.svg` tot mai rar (2–15 s) și la revenire trimite
  evenimentul `dm-reconnected`, la care spațiul de lucru reîncarcă utilizatorul și listele. Bucățile de program cerute
  fără rețea așteaptă legătura (`lazy.loadWithNetwork`); `index.html` spune „nu ajunge la server” și se reîncarcă singur.
- **Încărcarea interfeței**: `App.jsx` aduce separat scanerul și spațiul de lucru, `WindowView.jsx` aduce ferestrele
  rare la prima deschidere (`lib/lazy.js`); React și pictogramele stau în bucăți proprii. Dacă o bucată lipsește după o
  actualizare, pagina se reîncarcă o singură dată.
- **Costul la vedere**: factura înregistrată arată costul și marja fiecărei serii vândute (`insights.profit.line_margins`);
  registrul seriilor arată costul de acum și „Istoricul costului” (`GET /api/serials/<id>/cost-history/`); „Prețuri și
  grile” arată, la produsele cu serii, cel mai mic și cel mai mare cost din stoc.
- **Setări contabile** (`documents/accounting.py`, `features/documents/Accounting.jsx`): la ce conturi merge intrarea în
  1C. Schemele (Marfă 521.1 / 217.1 / 534.2, Servicii 521.1 / 713.9 / 534.2, altele adăugate de contabil) dau contul
  furnizorului, contul de debit și contul de TVA; pe rând se poate pune alt cont de debit (`DocumentLine.account`).
  Ajung în documentul 1C „Приходная налоговая накладная” ca `СчетПоставщика`, `СчетТМЦпоУм`, `СчетНДС` și, pe rând,
  `СчетТМЦ`. Un rând pe un cont care nu e de stocuri (nu începe cu 21) nu se trimite: în 1C cere articolul de
  cheltuieli, care încă nu e legat; documentul rămâne cu mesaj și se introduce de mână.

## Fluxul de lucru și rolurile

- **Stările** (`documents/flow.py`): Ciornă → La depozit → Scanat → Înregistrat → Finalizat. Intrarea și factura cu
  produse pe serii trec pe la depozit: operatorul le trimite, depozitarul scanează seriile în ecranul „De scanat”
  (`features/warehouse/ScanQueue.jsx`, `api/views/warehouse.py`), operatorul le înregistrează. „Finalizat” se deduce:
  factura are numărul e-Factura și documentul a ajuns în 1C (sau a fost bifat „Introdus în 1C”); pe contractul de
  numerar documentul e finalizat la înregistrare. Cât e la depozit, documentul nu se modifică.
- **Rolurile** (`api/access.py`): administrator (tot), operator (documentele de zi cu zi, doar cu data de azi; își
  anulează doar propriile înregistrări din aceeași zi; nu ajunge la setări, bancă sau scheme contabile) și depozitar
  (doar „De scanat”, fără prețuri și solduri). Rolurile vechi (contabil, director, vânzător, depozit) rămân în cod
  pentru conturile care le au deja, dar nu se mai pot atribui.
- **Cheltuiala adițională a facturii** (fila „Document”): agent, contract, sumă, valută, curs. La înregistrarea
  facturii devine un document automat „Cheltuială pe factură”, datorie către acel agent; dispare la anularea facturii.
  „Venit brut” = marja facturii minus această cheltuială.
- **Valuta** se poate alege și pe ofertă, cont de plată, rezervare, factură și retur de la client, la fel ca la intrare.

## Inventarierea pe scaner

- **Procesul** (`inventory/counting.py`, `api/views/counts.py`): se pornește o numărătoare pe un depozit; pe scaner se
  alege un produs (cod de bare sau căutare), se scanează seriile, „Finalizează produsul”, următorul. La produsele fără
  serii se scrie cantitatea. Fiecare scanare e salvată pe loc, deci numărătoarea se întrerupe și se reia oricând, și
  de pe alt aparat. Seriile se pot șterge una câte una sau toate, pentru rescanare; un produs finalizat se redeschide.
- **Poze și comentarii** pe produs sau pe o serie; poza se micșorează pe aparat și se ține în bază (`CountNote`).
- **Soldul inițial:** după închidere, administratorul creează din numărătoare un document de inventariere în ciornă,
  cu produsele, cantitățile și seriile. Costul e propus din ultima intrare sau din soldul 1C; rămâne de verificat.
- **Ecranul** (`features/counting/`): o coloană, butoane mari, câmpul de scanare mereu activ, fără tastatură pe ecran
  la scanare, sunet și vibrație la fiecare serie. Depozitarul vede doar acest ecran (`ScanShell`); ceilalți îl deschid
  din meniu sau cu adresa terminată în `#scan`.
- **Nomenclatorul:** din ecranul de numărare se adaugă și se modifică produse cu toate câmpurile, prin
  `/api/counts/product/`; nomenclatorul obișnuit rămâne închis pentru depozitar.

## Cursul valutar

Sunt două cursuri, cu rosturi diferite (`insights/rates.py`):

- **Cursul documentelor** (`rate_for`): încasările, plățile și extrasele trimise în 1C folosesc cursul oficial BNM al zilei.
- **Cursul implicit la afișare** (`display_rate`): coloanele proprii, lista de valute și costul în USD din rapoarte folosesc
  cursul maib, citit din oră în oră odată cu al celorlalte bănci (`insights/cursmd.py`). La calcule se ia „vinde” (cât te
  costă valuta), iar pentru încasări există „cumpără”. Când cursul maib lipsește, rămâne cel BNM.

Evidența e în lei. Nu există „cursul firmei”: implicit e maib, iar pe documentele de bani valuta și cursul se pot alege.

**Prețurile în valută.** Prețul unui produs poate fi scris în valuta produsului (ca în 1C). La vânzare se trece în lei la
cursul implicit al zilei documentului, deci se schimbă singur în fiecare zi (`catalog/prices.py`, `in_lei`; pe document:
`features/catalog/prices.js`, `leiPrice`). Prețul trimis site-ului este tot în lei. Fără curs prețul nu se inventează.

**Cursurile dilerilor** (`reconcile/dealer.py`). Dilerii care țin bilanțul cu noi în valuta lor (Accent, Ultra) au cursul
lor în fiecare zi. Nu se scrie de mână:

- La încărcarea raportului dilerului („Verificare cu agenții”), fiecare zi primește media ponderată a operațiunilor ei
  (`DealerRate`). Un raport nou pentru aceeași perioadă înlocuiește cursurile; luna închisă nu mai primește rapoarte.
- O zi fără operațiuni ia ultimul curs din raport. O zi pentru care raportul încă n-a venit arată cursul implicit, ca estimare.
- Cursul se aplică singur documentelor dilerului din acea zi, fără niciun pas de închidere, dar numai în soldul în valută
  cu dilerul (fișa contractului în valută). Sumele în lei, contabilitatea și 1C rămân la cursul oficial.
- **Corecția de curs** a unui document este diferența, în valută, dintre suma la cursul dilerului și suma la cursul implicit.
  Se vede pe fiecare zi și adunată pe lună, împreună cu semnalele: document care nu e în raport, linie din raport care
  lipsește din DM, curs al dilerului cu peste 1,5% față de cel implicit.
- Documentele dilerului puse pe contractul în lei de același fel (Bancă ori Cash, cele implicite) țin de contractul lui în valută.
- Dilerii se aleg din ecran (butonul „Dileri”: agentul și numele scurt); până se aleg, sunt agenții care au trimis un raport.
  Ultimul curs al fiecăruia e disponibil în coloanele proprii (`curs_accent_usd`).

**Ecranul** „Cursuri valutare” (Nomenclatoare → Bani, `features/rates/Rates.jsx`) are zilele lunii în stânga și cursurile
zilei în dreapta, iar pe file: luna întreagă pe o valută (cu media lunii), toate băncile zilei și corecțiile de curs.
Corecțiile și documentele dilerilor le vede doar cine vede banii.

## Agenții

Clienții și furnizorii sunt o singură listă, „Agenți”, fără împărțire pe roluri: cum a lucrat fiecare cu noi se vede din
documente (coloana „Folosit ca”).

- **Crearea** pornește de la codul fiscal (`features/partners/NewAgent.jsx`): datele vin de la SFS, iar un cod pe care îl
  are deja alt agent îl deschide pe acela. Codul fiscal e unic și pe server.
- **Fișa** (`features/catalog/PartnerFields.jsx`) are fila Generale așezată ca fișa produsului, fila Conturi bancare ca în 1C
  (lista, butoanele în dreapta, contul principal dedesubt) și fila Contracte.
- **Banca unui cont** se alege dintr-o fereastră cu lista băncilor pe aceleași coloane ca în 1C (BRANCH, MFO cu contul
  corespondent, denumirea cu adresa, SWIFT cu ACC), cu căutare în toate coloanele; pornește căutând banca din IBAN (`features/partners/BankPicker.jsx`).
- **Contractele:** fiecare agent pornește cu „Bancă” (principal) și „Cash”, în lei; altele, și în alte valute, se adaugă din
  fișă. Un document fără contract ales merge singur pe Cash dacă e plătit din casă, altfel pe cel de bancă, cu preferință
  pentru valuta documentului (`partners/services.py`, `default_contract`).
- **Codul din 1C** îl dă 1C la prima trimitere. Din setările sincronizării se poate porni trimiterea imediat după salvare.

## Bara unui ecran cu listă

Aceleași reguli pe toate listele (nomenclatoare, jurnal, bancă):

- **Un singur buton principal,** în stânga: „Produs nou”, „Nou”, „Extrage extrasul”.
- **Niciun buton stins.** Ce nu se poate face acum nu se arată. Acțiunile pe rândul ales stau în bara de sub listă
  (`selection-bar`), la dublu clic și la clic dreapta; apar doar când e ceva ales și doar cele care se pot face.
- **Căutarea** e lângă butonul principal și primește cursorul la deschidere. Din ea, săgețile, Enter și Insert lucrează pe listă.
- **Două meniuri:** „Filtre” (ce rânduri) și „⋯” (lucrurile rare: export, organizare). Un filtru pornit se vede ca etichetă
  lângă căutare, cu „×”. Coloanele în plus se pornesc din comutatoare: Stoc, Cost, 1C la produse; Sold, 1C la parteneri.
- **Trecerile spre alte ecrane** stau în meniu și în bara rapidă, nu printre acțiunile listei.
- **Coloanele fără nicio valoare** în vederea curentă nu se arată.
- **Taste:** Enter deschide, Insert creează, Delete șterge, F9 copiază, Esc închide.

- **Coloane proprii:** din Fișier → Setări afișare → Coloane, fiecare utilizator își adaugă coloane calculate în listele de
  produse și de parteneri, de exemplu „Cost dolari” cu formula `cost / curs_usd`. Coloana apare mereu sau odată cu un
  comutator (Stoc, Cost, 1C). Formula e citită și calculată de `lib/columns.js`, pas cu pas; nu se rulează ca program.
  Coloanele se țin cu setările de afișare ale utilizatorului și sunt verificate și pe server (`accounts/display.py`).
  O valoare nouă pentru formule se adaugă în `VARIABLES` din `lib/columns.js`, cu numele ei omenesc (`label`) și cu
  comutatorul care o încarcă (`needs`); un model gata făcut se adaugă în `TEMPLATES`. Ecranul propune singur când se vede
  coloana și avertizează dacă ar rămâne goală.

Funcțiile care hotărăsc ce se arată (`withValues`, `syncState`, `footActions` din `features/catalog/directoryActions.js`,
`selectionActions` din `features/documents/Journal.jsx`) sunt simple și au teste.

În liste, acțiunile de bază (nou, deschide, copiază, șterge) au butoane vizibile; clic dreapta le repetă și adaugă restul.
Dintr-o fișă se ajunge direct la ce ține de ea: din fișa partenerului la documente noi și la jurnalul lui, din fișa
produsului la documente cu produsul pe primul rând.

O comandă apare într-un singur meniu. Un tip nou de document apare singur în „Alte documente”, până primește un domeniu în `menus.js`.

## Verificări

Din `erp/backend`:

```bash
.venv/Scripts/python.exe -m ruff check .
```

```bash
.venv/Scripts/python.exe -m pytest -q
```

Din `erp/frontend`:

```bash
npm run lint
```

```bash
npm test
```

`deploy/publish.ps1` rulează toate aceste verificări și nu creează pachetul dacă una eșuează.
