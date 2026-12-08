"""Despre DM: versiunea instalata si ce s-a schimbat, pe intelesul celui care lucreaza in program."""
from datetime import datetime

from django.conf import settings

# Cele mai noi schimbari primele. Se completeaza la fiecare publicare.
WHATS_NEW = [
    ("25.11.2026", [
        "Intrarea în cont: Enter e prins direct de DM, nu doar lăsat browserului; merge și când lista de parole salvate "
        "sau o extensie oprea trimiterea.",
        "Intrarea în cont: Enter merge oriunde. În câmpul Utilizator trece la Parolă, în Parolă intră; un câmp gol primește "
        "un mesaj clar („Scrie parola.”), iar parola completată singură de browser e citită corect.",
        "Documentul sub cost la vânzător: mesajul nu mai spune pe ce rând e (din încercări s-ar fi aflat costul), iar "
        "încercarea rămâne în istoricul modificărilor pentru administrator. Ultimul preț al clientului se vede doar din "
        "documentele pe care rolul le vede.",
        "Tipărește deschide direct fereastra de tipar a browserului, fără fila intermediară; PDF-ul salvat primește numele "
        "documentului și al clientului. Previzualizarea a rămas în „Mai multe”. Listele se tipăresc la fel, direct.",
        "Din jurnal, mai multe documente bifate se tipăresc deodată, într-o singură fereastră, fiecare de la pagină nouă.",
        "Oferta și contul de plată: coloana Cod (și pe tipar); sub Preț, cel mai mic concurent, cu mov: clic pe el deschide "
        "„Prețuri la concurenți”, iar „Pune prețul” îl pune pe rând. Clic pe antetul unei coloane ordonează rândurile.",
        "Butoanele Stoc, Cost și 1C deasupra tabelului ofertei, ca în Produse: stocul în depozitul ofertei și în total, "
        "costul, câștigul și adaosul pe rând și câștigul total jos (doar pentru cine vede costurile, niciodată pe tipar), "
        "stocul din 1C.",
        "Sub Prețul special: ce a primit clientul ultima dată (vândut sau oferit), cu numărul și data documentului. Prețul "
        "sub cost se face roșu; vânzătorul nu poate înregistra o ofertă, un cont sau o factură sub cost: o face administratorul.",
        "„Creează factură” din ofertă verifică întâi stocul și spune ce lipsește din depozit.",
        "Coloane proprii pentru oferte și conturi (Setări afișare → Coloane): de exemplu Câștig în dolari, Preț special în "
        "euro, Față de piață %.",
        "Câmpul Client rămâne pe un rând, cu „…” la numele lungi; numele întreg se vede cu mouse-ul pe el.",
        "„Adaugă produse”: coloana Piață, butoanele Cost și 1C, ordonare cu clic pe antet, produsele folosite recent primele, "
        "literele găsite evidențiate; pe ofertă coșul pornește de la prețul din piață.",
        "Căutare mai deșteaptă peste tot (liste, ferestre de alegere, Ctrl+K, scaner): fără diacritice, cu o literă greșită "
        "sau două inversate („samsnug”), cuvintele în orice ordine, modelul lipit sau despărțit („mf3010”), codul pe scurt "
        "(„2538” pentru PRO.002538), tastatura rămasă pe rusă („ыфьыгтп” = samsung) și sinonime (carcasă = case = корпус). "
        "În Produse și în „Adaugă produse” merg și „sub 3000”, „peste 500”, „în stoc”.",
        "Oferta și contul de plată au coloanele de care e nevoie: Produs, Cantitate, U/m, Preț, Red. %, Preț special și "
        "Suma. Fără serii (se scriu pe factură, când marfa pleacă), fără cod, TVA, cost și profit pe rând.",
        "Prețul vine singur din piață când alegi produsul: cel mai mic preț al concurenților (întâi cei cu marfa în stoc) "
        "minus 10 lei, rotunjit în sus la 9, dar niciodată sub costul mediu plus 5%. Sub preț scrie de unde vine "
        "(„piață: Ultra”, „adaos minim”, „din fișă”), iar cu mouse-ul pe el vezi concurentul și costul. Fără preț la "
        "concurenți rămâne prețul din fișă sau din grila clientului.",
        "Reducerea și prețul special se scriu oricare din ele, celălalt se socotește. Pe oferta tipărită apar Prețul și "
        "Prețul special, cu ambele totaluri; contul de plată făcut din ofertă păstrează aceleași prețuri.",
        "„Mai multe” → „Recalculează prețurile din piață” aduce prețurile din nou, cu aceleași reduceri; „Regula prețului "
        "din piață…” schimbă câți lei sub concurent, adaosul minim și rotunjirea la 9.",
        "Tabelul ofertei aranjat: cantitatea, prețurile și suma au lățimi fixe și stau pe aceeași linie, produsul ia restul; "
        "produsul fără preț în fișă se vede („fără preț în fișă”).",
    ]),
    ("24.11.2026", [
        "Instalatorul nou pentru calculatoare (DM-Setup.exe): o fereastră cu pași (Bun venit, Verificare, Instalare, "
        "Gata), sigla DM și DemoTrade. Întâi verifică legătura cu serverul: rețeaua calculatorului, portul 443, "
        "certificatul și pagina DM. Când ceva nu merge, spune pe înțeles ce anume (rețea care nu e lăsată să intre, port "
        "oprit de FortiGate sau de un firewall, DM oprit pe server) și ce să-i ceri administratorului; „Copiază raportul” "
        "pune totul în clipboard.",
        "Apoi pune certificatul DM (doar cel verificat), iconița DM pe Desktop și în meniul Start și trece DM în "
        "Setări → Aplicații, de unde se poate dezinstala. Pornit pe un calculator care are deja DM, oferă „Repară” sau "
        "„Dezinstalează”. Nu cere drepturi de administrator; pentru mai multe calculatoare merge și fără ferestre "
        "(DM-Setup.exe /quiet).",
        "Instalatorul se descarcă din DM: Ajutor → „Instalează DM pe un calculator”. Pe un calculator nou merge și fără "
        "cont, din browser: https://192.168.154.10/api/client/setup/. Vine cu fiecare publicare, deci e mereu la zi.",
    ]),
    ("23.11.2026", [
        "Meniul contului și meniul clopoțelului refăcute: textul nu se mai rupe cuvânt cu cuvânt. Contul arată inițiala, "
        "numele, rolul și dispozitivul, tasta pentru blocarea ecranului și „Ieșire” separat. Notificările au fiecare "
        "pictograma și culoarea lor (roșu: ceva nu merge, galben: de văzut curând, violet: te așteaptă o lucrare).",
        "„Contul meu” are file: Profil, Securitate, Dispozitive, Conectări. Fiecare comandă din meniul contului deschide "
        "fila ei; meniul contului are și „Setări afișare”.",
        "Meniul nou „Ajutor”: Versiune și Ce e nou. „Fișier” e mai scurt (blocarea, ieșirea și setările de afișare sunt "
        "în meniul contului).",
        "Nume mai clare: „Profit și pierdere pe lună”, „Fișa contului de bani”; „Bani” în Nomenclatoare pentru toate "
        "rolurile; banca se deschide din Service și din bara rapidă.",
        "„Caută” (Ctrl+K) găsește și comenzile din meniuri: scrii „vechime” și apare „Vechimea stocului”, cu meniul ei.",
        "Sincronizarea cu 1C e mai simplă: produsele, agenții, intrările și ieșirile (facturile). Retururile, transferurile, "
        "inventarierile și plățile de casă rămân în DM și nu mai stau în coada spre 1C.",
        "Banca merge în 1C doar pe contul principal (contul bancar bifat implicit). Celelalte conturi se țin doar în DM: "
        "pe cardul lor scrie „doar în DM” și nu mai apar zile „de trimis în 1C”.",
        "Listele și rapoartele se tipăresc pe o foaie nouă: numele firmei, titlul, câte rânduri sunt și când s-a tipărit; "
        "rândurile numerotate, sumele la dreapta și adunate jos, antetul tabelului pe fiecare pagină, numărul paginii jos. "
        "Când coloanele sunt multe, foaia se întoarce singură pe lat.",
        "Oferta și contul de plată se tipăresc pe formele DemoTrade, în structura celor din Excel: logoul, datele firmei "
        "și ale băncii, o linie roșie lângă date și totaluri, un circuit discret în colțuri, fără serii. Oferta arată "
        "„Preț” și „Preț special” când există reducere sau prețul din fișa produsului e mai mare; contul e în română și "
        "rusă, cu plătitorul, valabilitatea, suma în litere și semnăturile.",
        "Oferta și contul: „Tipărește” le înregistrează singur (fără „Ciornă” pe hârtie); „Creează cont de plată” și "
        "„Creează factură” sunt butoane, nu mai stau sub „Mai multe”. Fără „OK” și „Închide” (fereastra se închide cu × "
        "sau Esc); fără coloanele „Garanție” și „Notă”.",
        "Contul de plată are „Valabil până la” (propus: 3 zile) și păstrează vânzătorul din ofertă. Câmpul „Firmă” "
        "apare în documente doar când sunt mai multe firme.",
        "Tipărire: oferta și contul ies pe o singură pagină (nu mai apare a doua pagină goală); fără alegerea limbii în "
        "fereastra de tipar; la „Salvează ca PDF” numele fișierului e tipul, numărul și clientul (de exemplu "
        "„Oferta OFR-000001 Client Demo SRL”); foaia din previzualizare se derulează o singură dată.",
    ]),
    ("21.11.2026", [
        "Întreținere: codul programului a fost reorganizat și simplificat (legătura cu 1C pe teme, verificările și "
        "potrivirea facturilor primite pe pași mici), cu teste noi. Nimic nu se schimbă în felul în care lucrezi.",
        "Pagina de start mai vie: cifrele cheie urcă la deschidere (0,7 secunde), iar pe cartonașe o lumină discretă urmărește "
        "mouse-ul. Cu „mișcare redusă” pornită în Windows, cifrele apar direct și lumina nu se animă.",
        "Pagina de start nouă, cu grafice: „Ritmul lunii” (vânzările cumulate față de luna trecută și unde închizi luna), "
        "„Marja pe grupe”, „Banii în următoarele 14 zile” (soldul previzionat din scadențele clienților și ale furnizorilor), "
        "„Cine ne datorează” pe vechime, „Stocul pe vechime”, „Mai scumpi decât piața”, cursul BNM și „Când se vinde” "
        "(zilele și orele cu cele mai multe vânzări). Fiecare rol vede doar ce are voie.",
        "Bara rapidă mai curată: la vedere stau Intrare, Factură, Încasare și Plată; oferta, contul, rezervarea, asamblarea, "
        "inventarul și transferul sunt sub „Alte documente”. Pe telefon, toate documentele noi sunt sub butonul „Nou”.",
        "Jurnalul are un singur rând de unelte: firma, depozitul, vânzătorul, produsul sau seria și filtrele salvate sunt sub "
        "„Filtre” (cu numărul celor alese). Rândurile au aceeași înălțime, iar documentele automate au eticheta „auto”.",
        "Rapoartele au un singur buton „Exportă” (tipărire, fișier pentru Excel), deci bara nu se mai rupe pe două rânduri. "
        "În nomenclator, „Trimite în 1C” e un buton secundar; acțiunea principală rămâne „… nou”.",
        "Filele de al doilea nivel (jurnal, bancă) sunt text subliniat, nu încă un rând de pastile negre. Listele goale spun "
        "ce poți face. Textul, colțurile și culorile urmează aceeași scară peste tot, și în tema întunecată.",
        "Pagina de start: operatorul își vede doar munca lui (vânzările, ciornele, topurile) și blocul „Munca mea” cu "
        "ofertele, rezervările și bonusul. „Ultimele documente” nu mai arată documentele făcute automat.",
        "Pagina de start are cifra nouă „Datorăm furnizorilor”, iar „De rezolvat azi” arată și intrările neplătite "
        "furnizorilor la termen, contractele care expiră, produsele sub stocul minim și sarcinile automate eșuate.",
        "Stare și sarcini: o sarcină care n-a mai rulat de mult apare „Întârziată” (agent oprit, sarcină blocată), iar "
        "verificările sistemului (agentul 1C, legăturile, discurile, certificatele) sunt în aceeași pagină. Administrare → "
        "Stare și sarcini e aceeași pagină. Tabelele se văd întregi, istoricul are filtrul „Doar eșuate”.",
        "Pagina de start mai aerisită: cifrele cheie stau pe un rând pe ecran lat (câte trei pe ecran mediu, câte două pe "
        "telefon), vânzările de azi sunt în cartonașul lunii, iar graficul arată din nou marja ca parte violet din bară "
        "și nu mai are bară de derulare. Paginile apar mai repede, fără animații lungi.",
        "Stare și sarcini: problemele sunt primele în lista sistemului, titlurile cartonașelor nu se mai taie, iar pe "
        "telefon cartonașele stau câte două pe rând.",
        "Certificatul serverului se vede separat de cel al autorității DM pentru telefoane: primul vine din verificarea "
        "orară, deci arată când HTTPS chiar nu mai merge.",
    ]),
    ("20.11.2026", [
        "Depozitarul ajunge direct la ecranul de scaner: aplicația nu mai deschide întâi spațiul de lucru obișnuit și nu mai "
        "încarcă nomenclatorul înainte, deci pe terminal pornește mult mai repede.",
        "Securitate: DM se deschide din rețea doar prin adresa https://192.168.154.10; adresa veche cu :8000 nu mai merge. "
        "Paginile rulează doar codul aplicației, iar browserul ține minte să folosească numai conexiunea sigură.",
        "Instalarea pe calculatoare (DM-Setup.exe) pune și certificatul DM, deci DM se deschide fără avertisment.",
        "Versiunile noi ajung pe server direct de pe calculatorul de dezvoltare, verificate și semnate, fără conectare la distanță.",
        "Cost pe fiecare serie: la intrare, butonul „Cost pe fiecare serie” din panoul de serii dă fiecărei bucăți costul ei "
        "(marfa second-hand). Scanezi seria, scrii costul, Enter; din Excel lipești două coloane: seria și costul. Prețul "
        "rândului devine media, iar la vânzare fiecare serie vine cu costul ei.",
        "Document nou: „Reevaluarea costului” (Documente → Depozit), ca „Переоценка себестоимости” din TN. Scanezi seriile, "
        "vezi costul de acum și scrii costul nou, sau „+/− lei” pe toate. Schimbă doar costul din DM, nu pleacă în 1C.",
        "Costul la vedere: factura arată costul și marja fiecărei serii, registrul seriilor are „Istoricul costului”, iar "
        "„Prețuri și grile” arată la produsele cu serii cel mai mic și cel mai mare cost din stoc.",
        "Returul la furnizor al unei serii cu cost propriu pleacă la costul ei din intrare, nu la media rândului; "
        "un preț scris de mână rămâne.",
        "Cheltuieli pe intrare: în fila „Document” a intrării scrii transportul și vama, cui le datorezi și suma în lei. "
        "La înregistrare se împart pe rânduri după valoare și intră în costul mărfii și al fiecărei serii; fiecare devine "
        "datorie către agentul ei, iar în 1C pleacă „Дополнительные расходы” legat de intrare, ca cele introduse de contabil.",
        "Cheltuielile unei intrări trimise din nou în 1C nu mai creează al doilea „Дополнительные расходы”.",
        "Factura transportatorului sau a declarantului vamal din e-Factura devine cheltuială pe intrare: clic dreapta pe "
        "factură → „Este cheltuială pe o intrare”, alegi intrarea (în ciornă) și suma fără TVA intră în cheltuielile ei. "
        "Factura nu mai apare printre cele fără intrare; dacă ștergi rândul din intrare, factura se eliberează.",
        "DM se deschide mai repede: ferestrele mai rare se încarcă abia la prima deschidere, iar scanerul depozitarului "
        "nu mai aduce restul programului. După o actualizare, o fereastră deschisă reîncarcă singură pagina.",
        "Când pică rețeaua sau serverul repornește, DM nu mai rămâne pe ecran alb: sus apare „Fără legătură cu serverul”, "
        "ce ai scris rămâne pe ecran, iar când revine legătura datele se reîncarcă singure.",
        "e-Factura recunoaște facturile de transport și de vamă: în listă scrie „Pare cheltuială: transport” (sau vamă), iar "
        "dublu clic deschide direct legarea de intrare. Furnizorul legat o dată e recunoscut și data viitoare. Dacă firma "
        "nu e în agenți, o creezi chiar din fereastră.",
        "Sarcină nouă: „Certificatul HTTPS al serverului”, verificat din oră în oră. Dacă nu se reînnoiește la timp sau a "
        "expirat, administratorul vede avertizarea la clopoțel și în Service → Stare și sarcini, înainte ca telefoanele "
        "să nu mai deschidă DM.",
        "Securitate: răspunsurile serverului nu mai spun ce program rulează în spate. Legarea unei facturi ca cheltuială "
        "cere dreptul de a schimba intrările (operatorul: doar intrările de azi).",
    ]),
    ("19.11.2026", [
        "Prețuri și grile: coloana „Concurenți” arată cel mai mic preț găsit la Ultra, Xstore, Atehno, Nanoteh și Neo Computer "
        "și cu cât ești peste sau sub el. Clic pe preț deschide toate ofertele; „Caută acum” citește pe loc paginile produsului.",
        "Prețurile concurenților se citesc singure în fiecare noapte; sarcina se vede în Service → Stare și sarcini.",
        "La concurenți: se ia prețul afișat cumpărătorului, iar dacă diferă de datele paginii oferta așteaptă confirmarea ta. "
        "Altă variantă (Ti, Pro, Plus…), altă culoare sau altă marcă este alt produs. Se vede prețul dinainte și când s-a schimbat.",
        "La concurenți se găsesc și produsele fără cod de model (Redmi Note 13, Samsung 990 PRO, hAP ax2, RTX 4060). Un preț foarte "
        "departe de al nostru, un consumabil compatibil sau o husă nu mai sunt luate drept același produs. Citirea de noapte e mai rapidă.",
        "Prețuri și grile: filtru pe grupă, filtre rapide (fără preț, sub cost, mai scump decât piața), coloana „Ultima intrare”, "
        "adaosul în procente și „Schimbă în grup” după o regulă, cu prețul vechi și cel nou înainte de salvare.",
        "Prețuri și grile, mai repede: un preț salvat schimbă doar rândul lui și cursorul rămâne unde l-ai dus; Enter și săgețile "
        "trec pe rândul următor; căutarea nu mai sacadează; rândurile sunt mai dese; grupele apar pe niveluri.",
        "Prețuri și grile: sortare după Concurenți, Adaos, Ultima intrare și Retail; „Schimbă în grup” lucrează pe toate produsele "
        "care trec de filtre; din fereastra ofertelor pui prețul „sub piață cu X lei” dintr-un clic.",
        "Datele se scriu și se văd peste tot ca zi.lună.an (19.11.2026); se pot scrie scurt: 19.11 sau 191126.",
        "O singură cifră pentru datorii: pagina de start, jurnalul și raportul „De încasat” socotesc la fel.",
        "Încasarea arată facturile neplătite ale partenerului; „Încasează” pune suma rămasă și numărul facturii.",
        "Raport nou: „Diferențe de curs” (Rapoarte → Bani), pe partener și valută. Doar de citit.",
        "Tipul de curs al documentului în valută apare pe tipar, în jurnal și în fila „Istoric”.",
        "Factura primită: rândurile fără produs stau primele, cuvintele comune sunt evidențiate, o propunere refuzată nu se mai "
        "face, iar „Este serviciu” creează rândul ca serviciu, care nu intră în stoc.",
        "Coduri de furnizor: legăturile care par greșite sunt marcate „de verificat”.",
        "Avertizare când scrii un produs sau un agent cu o denumire care există deja.",
        "În document, „Înregistrează” este primul buton. Transferul arată cât este în depozitul din care pleacă marfa.",
        "Lista de produse arată mereu prețul de vânzare. Meniul Rapoarte încape întreg pe ecran.",
    ]),
    ("18.11.2026", [
        "Tipuri de curs pe documente: BNM, băncile de pe curs.md și dilerii; cursul implicit pe fiecare fel de document se alege "
        "în Bani → Cursuri valutare → „Tipuri de curs”.",
        "Butonul „e-Factura” în bara rapidă, cu numărul facturilor primite care nu au încă intrare.",
        "Fereastra facturii primite recunoaște produsele după model, propune ce e apropiat și creează produsele lipsă scrise "
        "în stilul nomenclatorului (notebook, All-in-One, monitor, TV, cu specificații).",
        "Factura și intrarea: drumul documentului ca bandă sub titlu, factura furnizorului și scadența în antet.",
        "Factura pleacă în 1C ca cea introdusă de mână, cu verificări înainte de trimitere.",
    ]),
    ("17.11.2026", [
        "Meniul „Fișier” are comenzi noi: blocarea ecranului, data de lucru, numerotarea documentelor, import, export, "
        "ecranul de scaner, certificatul pentru telefon și această fereastră.",
        "Administrare este o singură fereastră, cu secțiuni: starea sistemului, conexiuni, utilizatori, reguli, jurnale și server.",
        "Clic dreapta pe orice rând de tabel: acțiunile rândului, copiere și salvare ca fișier.",
        "Jurnal unic de operațiuni, cu filtre și export.",
        "Nomenclatoare: meniu scurt, fereastra „Bani” (conturi, articole, reguli bancă, cursuri), grile de preț, coduri de furnizor.",
        "În listele din Nomenclatoare: același clic dreapta și aceleași taste (Enter, Insert, F9, F2, Delete), "
        "selecție multiplă, căutare, iar sortarea și filtrele se țin minte.",
        "Ștergerea din liste se poate anula câteva secunde. Clic dreapta pe antetul unui tabel alege coloanele; lista se poate tipări.",
        "Noi: legătură de furnizor adăugată de mână, unirea a două articole, ștergerea contractelor și a conturilor nefolosite, "
        "mutarea regulilor de bancă mai sus sau mai jos.",
        "Documente: meniu cu pictograme, retur pornit din factură sau intrare, șabloane și fereastra „Depozit: scanare”.",
        "În document: întrebare la închiderea cu modificări, ștergerea unui rând se poate anula, Ctrl+S, Ctrl+Enter, Ctrl+P, "
        "butonul „Mai multe”, fila „Istoric”, lipire din Excel, căutare și selecție multiplă pe rânduri.",
        "Jurnale: perioadă rapidă (Azi, Săptămâna, Luna…), filtru de stare cu numere, sortare, coloane alese, taste, "
        "previzualizare în dreapta, totaluri pe tip, căutare după produs sau serie și filtre salvate.",
        "Rapoarte: meniu pe grupe; în fiecare raport sortare, căutare, perioadă rapidă, total, tipărire și salvare ca fișier. "
        "Clic dreapta pe un rând arată documentele din spatele cifrei.",
        "Rapoarte noi: Mișcarea stocului, Marfă fără mișcare, De plătit, Registrul de casă, Vânzări pe produs, grupă și client.",
        "Service: ferestrele „Bancă” și „e-Factura” cu secțiuni, numărul lucrurilor care așteaptă chiar în meniu și ecranul "
        "„Stare și sarcini”, cu sarcinile automate și istoricul lor.",
        "Ferestre: taste pentru următoarea, anterioara, închidere și redeschiderea ultimei închise; Alt+1…9; file care se trag, "
        "lista tuturor ferestrelor, două ferestre alături și spații de lucru salvate.",
        "Clopoțelul de lângă nume arată ce te așteaptă: documente venite de la depozit, sincronizări eșuate, facturi respinse.",
    ]),
    ("16.11.2026", [
        "Inventariere pe scaner cu nomenclator pe grupe, comentarii, poze și jurnal.",
        "Aceleași reguli pentru serii peste tot: fără spații, cu litere mari, fără dubluri.",
        "Prețuri cu TVA și fluxul cu depozitul pentru marfa cu serii.",
    ]),
]


def installed_at(version):
    """Versiunea poarta data publicarii: erp-20261117-103002."""
    try:
        return datetime.strptime(version.removeprefix("erp-"), "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def info():
    version = settings.ERP_VERSION
    return {
        "version": version or "dezvoltare",
        "published": installed_at(version),
        "news": [{"date": date, "items": items} for date, items in WHATS_NEW],
    }
