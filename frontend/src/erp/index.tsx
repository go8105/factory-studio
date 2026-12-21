import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { ErpLayout } from "./ErpLayout";
import { Partners } from "./Partners";
import { Items } from "./Items";
import { Prices } from "./Prices";
import { Accounts } from "./Accounts";
import { Organization } from "./Organization";
import { PurchaseRequests } from "./PurchaseRequests";
import { PurchaseOrders } from "./PurchaseOrders";
import { Returns, SALES_RETURN, PURCHASE_RETURN } from "./Returns";
import { SalesStatus, PurchaseStatus, StockStatus } from "./Status";
import { ExpenseClaims } from "./ExpenseClaims";
import { JournalEntries } from "./JournalEntries";
import { Unposted } from "./Unposted";
import { Books } from "./Books";
import { TrialBalance } from "./TrialBalance";
import { Statements } from "./Statements";
import { Closing } from "./Closing";
import { VatReturns } from "./VatReturns";
import { Aging } from "./Aging";
import { Banking } from "./Banking";
import { Cards } from "./Cards";
import { CashPlan } from "./CashPlan";
import { CostRuns } from "./CostRuns";
import { Profit } from "./Profit";
import { Budgets } from "./Budgets";
import { FixedAssets } from "./FixedAssets";
import { Quotations } from "./Quotations";
import { SalesPlans } from "./SalesPlans";
import { SalesOrders } from "./SalesOrders";
import { ShipmentOrders } from "./ShipmentOrders";
import { Shipments } from "./Shipments";
import { SalesRecords } from "./SalesRecords";
import { TaxInvoices } from "./TaxInvoices";
import { Receivables } from "./Receivables";
import { Receipts } from "./Receipts";
import { PurchaseInvoices } from "./PurchaseInvoices";
import { PAYABLE } from "./settlement";
import { Dashboard } from "./Dashboard";
export default function ErpRoutes() {
  return (
    <Routes>
      <Route element={<ErpLayout />}>
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="quotations" element={<Quotations />} />
        <Route path="sales-plans" element={<SalesPlans />} />
        <Route path="sales-orders" element={<SalesOrders />} />
        <Route path="shipment-orders" element={<ShipmentOrders />} />
        <Route path="shipments" element={<Shipments />} />
        <Route path="sales-records" element={<SalesRecords />} />
        <Route path="tax-invoices" element={<TaxInvoices />} />
        <Route path="receivables" element={<Receivables />} />
        <Route path="receipts" element={<Receipts />} />
        <Route path="purchase-invoices" element={<PurchaseInvoices />} />
        <Route path="payables" element={<Receivables side={PAYABLE} />} />
        <Route path="payments" element={<Receipts side={PAYABLE} />} />
        <Route path="partners" element={<Partners />} />
        <Route path="items" element={<Items />} />
        <Route path="partner-prices" element={<Prices />} />
        <Route path="accounts" element={<Accounts />} />
        <Route path="organization" element={<Organization />} />
        <Route path="sales-returns" element={<Returns side={SALES_RETURN} />} />
        <Route path="sales-status" element={<SalesStatus />} />
        <Route path="purchase-requests" element={<PurchaseRequests />} />
        <Route path="purchase-orders" element={<PurchaseOrders />} />
        <Route
          path="purchase-returns"
          element={<Returns side={PURCHASE_RETURN} />}
        />
        <Route path="purchase-status" element={<PurchaseStatus />} />
        <Route path="stock-status" element={<StockStatus />} />
        <Route path="expense-claims" element={<ExpenseClaims />} />
        <Route path="journal-entries" element={<JournalEntries />} />
        <Route path="unposted" element={<Unposted />} />
        <Route path="books" element={<Books />} />
        <Route path="trial-balance" element={<TrialBalance />} />
        <Route path="statements" element={<Statements />} />
        <Route path="closing" element={<Closing />} />
        <Route path="vat-returns" element={<VatReturns />} />
        <Route path="aging" element={<Aging />} />
        <Route path="bank-accounts" element={<Banking />} />
        <Route path="corporate-cards" element={<Cards />} />
        <Route path="cash-plan" element={<CashPlan />} />
        <Route path="cost-runs" element={<CostRuns />} />
        <Route path="profit" element={<Profit />} />
        <Route path="budgets" element={<Budgets />} />
        <Route path="fixed-assets" element={<FixedAssets />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
