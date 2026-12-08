import React, { Suspense } from "react";
import { lazyNamed } from "../lib/lazy.js";
import { Directory } from "../features/catalog/Directory.jsx";
import { DocumentWindow } from "../features/documents/DocumentWindow.jsx";
import { Journal } from "../features/documents/Journal.jsx";

// Ferestrele mai rare se aduc abia la prima deschidere; jurnalul, nomenclatoarele si documentul vin cu programul.
const BankHub = lazyNamed(() => import("../features/bank/BankHub.jsx"), "BankHub");
const EFacturaHub = lazyNamed(() => import("../features/efactura/EFacturaHub.jsx"), "EFacturaHub");
const ServiceStatus = lazyNamed(() => import("../features/service/ServiceStatus.jsx"), "ServiceStatus");
const CashRegister = lazyNamed(() => import("../features/reports/MoreReports.jsx"), "CashRegister");
const DeadStock = lazyNamed(() => import("../features/reports/MoreReports.jsx"), "DeadStock");
const Payables = lazyNamed(() => import("../features/reports/MoreReports.jsx"), "Payables");
const StockMovement = lazyNamed(() => import("../features/reports/MoreReports.jsx"), "StockMovement");
const FxDifferences = lazyNamed(() => import("../features/reports/FxDifferences.jsx"), "FxDifferences");
const MoneyHub = lazyNamed(() => import("../features/treasury/MoneyHub.jsx"), "MoneyHub");
const ScanHub = lazyNamed(() => import("../features/warehouse/ScanHub.jsx"), "ScanHub");
const AdminHub = lazyNamed(() => import("../features/admin/AdminHub.jsx"), "AdminHub");
const Exchange = lazyNamed(() => import("../features/desk/Exchange.jsx"), "Exchange");
const Account = lazyNamed(() => import("../features/admin/Account.jsx"), "Account");
const Prices = lazyNamed(() => import("../features/catalog/Prices.jsx"), "Prices");
const ClientCard = lazyNamed(() => import("../features/partners/ClientCard.jsx"), "ClientCard");
const ProductCard = lazyNamed(() => import("../features/catalog/ProductCard.jsx"), "ProductCard");
const Reorder = lazyNamed(() => import("../features/catalog/Reorder.jsx"), "Reorder");
const PrintPreview = lazyNamed(() => import("../features/documents/PrintPreview.jsx"), "PrintPreview");
const AgingReport = lazyNamed(() => import("../features/reports/AgingReport.jsx"), "AgingReport");
const Receivables = lazyNamed(() => import("../features/reports/Receivables.jsx"), "Receivables");
const BonusReport = lazyNamed(() => import("../features/reports/BonusReport.jsx"), "BonusReport");
const PnlReport = lazyNamed(() => import("../features/reports/PnlReport.jsx"), "PnlReport");
const ProfitReport = lazyNamed(() => import("../features/reports/ProfitReport.jsx"), "ProfitReport");
const PartnerBalances1C = lazyNamed(() => import("../features/reports/PartnerBalances1C.jsx"), "PartnerBalances1C");
const AgentReconcile = lazyNamed(() => import("../features/reconcile/AgentReconcile.jsx"), "AgentReconcile");
const CompanyHub = lazyNamed(() => import("../features/setup/CompanyHub.jsx"), "CompanyHub");
const Serials = lazyNamed(() => import("../features/reports/Serials.jsx"), "Serials");
const Statement = lazyNamed(() => import("../features/reports/Statement.jsx"), "Statement");
const StockReport = lazyNamed(() => import("../features/reports/StockReport.jsx"), "StockReport");
const Sync1C = lazyNamed(() => import("../features/sync1c/Sync1C.jsx"), "Sync1C");
const Contracts = lazyNamed(() => import("../features/reconcile/Contracts.jsx"), "Contracts");
const RefLists = lazyNamed(() => import("../features/setup/RefLists.jsx"), "RefLists");
const SupplierCodes = lazyNamed(() => import("../features/catalog/SupplierCodes.jsx"), "SupplierCodes");

const VIEWS = {
  directory: (view) => <Directory kind={view.directory} startNew={view.startNew} />,
  journal: (view) => <Journal docType={view.docType} mode={view.mode} partnerId={view.partnerId} start={view.start} />,
  stock: () => <StockReport />,
  serials: () => <Serials />,
  aging: () => <AgingReport />,
  receivables: () => <Receivables />,
  profit: (view) => <ProfitReport group={view.group} asked={view.asked} />,
  stockMovement: () => <StockMovement />,
  deadStock: () => <DeadStock />,
  payables: () => <Payables />,
  fxDifferences: () => <FxDifferences />,
  cashRegister: () => <CashRegister />,
  pnl: () => <PnlReport />,
  bonus: () => <BonusReport />,
  bankHub: (view) => <BankHub tab={view.tab} asked={view.asked} />,
  efacturaHub: (view) => <EFacturaHub tab={view.tab} asked={view.asked} />,
  serviceStatus: () => <ServiceStatus />,
  // Ferestre tinute minte dinaintea ferestrelor „Bancă” si „e-Factura”.
  bank: () => <BankHub tab="import" />,
  maib: () => <BankHub tab="accounts" />,
  bankJournal: () => <BankHub tab="journal" />,
  partners1c: () => <PartnerBalances1C />,
  agentReconcile: () => <AgentReconcile />,
  scan: (view) => <ScanHub tab={view.tab} asked={view.asked} onScanner={() => { window.location.hash = "#scan"; }} />,
  // Ferestre tinute minte dinaintea ferestrei „Depozit: scanare”.
  scanQueue: () => <ScanHub tab="queue" onScanner={() => { window.location.hash = "#scan"; }} />,
  counts: () => <ScanHub tab="counts" onScanner={() => { window.location.hash = "#scan"; }} />,
  money: (view) => <MoneyHub tab={view.tab} asked={view.asked} />,
  // Ferestre tinute minte dinaintea ferestrei „Bani”.
  rates: () => <MoneyHub tab="rates" />,
  categories: () => <MoneyHub tab="categories" />,
  bankRules: () => <MoneyHub tab="rules" />,
  contracts: () => <Contracts />,
  lists: (view) => <RefLists list={view.list} asked={view.asked} />,
  supplierCodes: () => <SupplierCodes />,
  company: (view) => <CompanyHub tab={view.tab} asked={view.asked} />,
  incoming: () => <EFacturaHub tab="incoming" />,
  efacturaOutgoing: () => <EFacturaHub tab="outgoing" />,
  efacturaPartners: () => <EFacturaHub tab="partners" />,
  sync1c: () => <Sync1C />,
  exchange: (view) => <Exchange tab={view.tab} asked={view.asked} />,
  admin: (view) => <AdminHub tab={view.tab} asked={view.asked} params={view.params} />,
  account: (view) => <Account tab={view.tab} asked={view.asked} />,
  print: (view) => <PrintPreview docId={view.docId} form={view.form} />,
  prices: () => <Prices />,
  client: (view) => <ClientCard partnerId={view.partnerId} />,
  productCard: (view) => <ProductCard productId={view.productId} />,
  reorder: () => <Reorder />,
  statement: (view) => <Statement subject={view.subject} />,
  document: (view, { ready, onClose, onTitle, guardKey }) => ready && (
    <DocumentWindow docType={view.docType} docId={view.docId} preset={view.preset} onClose={onClose} onTitle={onTitle} guardKey={guardKey} />
  ),
};

/** Ecranul exista in aceasta versiune? O fereastra tinuta minte din alta versiune poate cere unul scos. */
export const knownKind = (kind) => Object.hasOwn(VIEWS, kind);

export function WindowView({ view, ...rest }) {
  if (!knownKind(view.kind)) return <section className="content"><p className="muted">Acest ecran s-a mutat. Închide fereastra și deschide-l din meniu.</p></section>;
  return <Suspense fallback={<section className="content"><p className="muted" role="status">Se încarcă…</p></section>}>{VIEWS[view.kind](view, rest)}</Suspense>;
}
