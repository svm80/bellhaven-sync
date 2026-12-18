export interface Account {
  account_id: string;
  name: string;
  status: string;
  parent_name: string;
  parent_id: string;
  billing_street: string;
  billing_city: string;
  billing_state: string;
  billing_zip: string;
  phone: string;
  care_type: string;
  lifetime_revenue: number;
  outstanding_ar: number;
  note: string;
  duplicate_of_account: string;
  chow_current_account: string;
}
export type Site = {
  name: string;
  street: string;
  city: string;
  state: string;
  zip: string;
  phone: string;
  care_offerings: string[];
  source_url: string;
};
export type Item = {
  id: string;
  site: Site | null;
  target: Account | null;
  kind: string;
  state: string;
  candidates: Account[];
  changes: Record<string, string>;
  create: Record<string, string> | null;
  reason: string;
  caution: boolean;
  parent: string;
};
export type Decision = {
  item: Item;
  state: string;
  at: string;
  comment: string;
  created_id?: string;
  after?: Account;
  created?: Account;
};
export type Queue = {
  items: Item[];
  history: Decision[];
  accounts: number;
  sites: number;
  asOf: number;
  nonce: string;
  demo: boolean;
  connected: boolean;
  mapToken: string;
};
export const place = (p: Item) =>
  p.site ?? {
    name: p.target!.name,
    city: p.target!.billing_city,
    state: p.target!.billing_state,
    street: p.target!.billing_street,
    zip: p.target!.billing_zip,
  };
export const reviewed = (p: Item) => ["Rejected", "Applied"].includes(p.state);
export const color = (p: Item) =>
  p.state === "Pending"
    ? p.kind === "Ownership transfer"
      ? "#bbabff"
      : "#f4c277"
    : p.state === "Matched"
      ? "#72d4ba"
      : reviewed(p)
        ? "#9ec3e9"
        : "#ff9080";
