import type { PdfInfo } from "./types";

export interface IndexedPdfMeta extends PdfInfo {
  shortLabel: string;
}

export const FALLBACK_PDFS: IndexedPdfMeta[] = [
  {
    filename: "rbi_agency_commission_2026.pdf",
    shortLabel: "Agency Commission 2026",
    title: "Conduct of Government Business by Agency Banks (2026)",
    pages: 0,
  },
  {
    filename: "rbi_govt_pension_disbursement_2026.pdf",
    shortLabel: "Pension Disbursement 2026",
    title: "Disbursement of Government Pension by Agency Banks (2026)",
    pages: 0,
  },
  {
    filename: "rbi_relief_savings_bonds.pdf",
    shortLabel: "Relief/Savings Bonds",
    title: "Relief / Savings Bonds Master Directions",
    pages: 0,
  },
  {
    filename: "rbi_lab_branch_authorisation_2025.pdf",
    shortLabel: "LAB Branch Auth 2025",
    title: "Local Area Banks — Branch Authorisation (2025)",
    pages: 0,
  },
  {
    filename: "rbi_prepaid_payment_instruments_ppi.pdf",
    shortLabel: "Prepaid Instruments (PPI)",
    title: "Prepaid Payment Instruments (PPIs) Master Directions",
    pages: 0,
  },
  {
    filename: "rbi_card_based_transactions_2026.pdf",
    shortLabel: "Card Transactions 2026",
    title: "Card-Based & Contactless Transactions (2026)",
    pages: 0,
  },
  {
    filename: "rbi_atm_pos_cash_withdrawal_2026.pdf",
    shortLabel: "ATM & PoS Withdrawals",
    title: "ATM & PoS Cash Withdrawal Rules (2026)",
    pages: 0,
  },
  {
    filename: "rbi_note_sorting_machines_2026.pdf",
    shortLabel: "Note Sorting Machines",
    title: "Note Sorting Machines & Authentication (2026)",
    pages: 0,
  },
  {
    filename: "rbi_currency_distribution_penalties_2026.pdf",
    shortLabel: "Currency Distribution",
    title: "Currency Distribution & Penalties (2026)",
    pages: 0,
  },
  {
    filename: "rbi_unique_identifiers_lei_uti_2026.pdf",
    shortLabel: "Unique IDs (LEI & UTI)",
    title: "Unique Identifiers — LEI & UTI (2026)",
    pages: 0,
  },
];

export const INDEXED_PDFS = FALLBACK_PDFS;

export function getShortDocLabel(filename: string): string {
  const match = FALLBACK_PDFS.find((p) => p.filename === filename);
  if (match) return match.shortLabel;
  return filename
    .replace(/^rbi_/i, "")
    .replace(/\.pdf$/i, "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}
