import { clearAuth, getToken } from "../lib/auth";

const BASE = "/api/v1";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  const token = getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const response = await fetch(`${BASE}${path}`, { ...options, headers });
  if (response.status === 401) {
    clearAuth();
    if (!window.location.pathname.startsWith("/login")) window.location.href = "/login";
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = body.detail;
    throw new Error(
      typeof detail === "string" ? detail : `Request failed (${response.status})`
    );
  }
  return response.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "POST", body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  /** multipart/form-data — don't set Content-Type, the browser adds the boundary. */
  upload: <T>(path: string, form: FormData) => {
    const token = getToken();
    const headers: Record<string, string> = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    return fetch(`${BASE}${path}`, { method: "POST", body: form, headers }).then(
      async (response) => {
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(body.detail || `Upload failed (${response.status})`);
        }
        return response.json() as Promise<T>;
      }
    );
  },
};

/** Downloads go through fetch, not a plain <a href>, so the auth header
 *  travels with them — the export endpoints are not public. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const response = await fetch(`${BASE}${path}`, { headers });
  if (!response.ok) throw new Error(`Download failed (${response.status})`);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** Photos are auth-gated too, so they can't go straight into an <img src>. */
export async function fetchPhotoUrl(fillId: string): Promise<string> {
  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const response = await fetch(`${BASE}/fills/${fillId}/photo`, { headers });
  if (!response.ok) throw new Error("No photo");
  return URL.createObjectURL(await response.blob());
}

// ── Types mirroring the backend schemas ──────────────────────

export type Severity = "review" | "investigate";
export type AnomalyStatus = "open" | "cleared" | "confirmed";
export type AnomalyCategory = "misuse" | "maintenance" | "data" | "yard";
export type AnomalyKind =
  | "over_consumption"
  | "unaccounted_distance"
  | "over_capacity_fill"
  | "odometer_rollback"
  | "implausible_consumption"
  | "rapid_refill"
  | "missing_odometer"
  | "tank_shortfall"
  | "efficiency_drift";

export interface Truck {
  id: string;
  plate: string;
  label: string | null;
  make_model: string | null;
  tank_capacity_l: number;
  nominal_l_per_100km: number;
  pump_tag_code: string | null;
  gps_device_id: string | null;
  is_active: boolean;
  notes: string | null;
  baseline_l_per_100km: number | null;
  baseline_is_learned: boolean;
  baseline_samples: number;
}

export interface Driver {
  id: string;
  full_name: string;
  phone: string | null;
  license_no: string | null;
  pump_tag_code: string | null;
  hired_on: string | null;
  is_active: boolean;
}

export interface Route {
  id: string;
  name_en: string;
  name_ar: string | null;
  origin: string;
  destination: string;
  distance_km: number;
  elevation_gain_m: number;
  typical_minutes: number | null;
  is_round_trip: boolean;
  is_active: boolean;
  notes: string | null;
  effective_km: number;
}

export interface Trip {
  id: string;
  truck_id: string;
  truck_plate: string;
  driver_id: string;
  driver_name: string;
  route_id: string | null;
  route_name: string | null;
  started_at: string;
  ended_at: string | null;
  distance_km: number;
  delay_minutes: number;
  delay_reason: string | null;
  cargo_note: string | null;
  source: "manual" | "gps";
}

export interface Fill {
  id: string;
  truck_id: string;
  truck_plate: string;
  driver_id: string;
  driver_name: string;
  filled_at: string;
  liters: number;
  odometer_km: number | null;
  is_full_tank: boolean;
  price_per_liter: number | null;
  cost: number | null;
  source: "manual" | "pump" | "imported";
  notes: string | null;
  has_photo: boolean;
  revision: number;
  deleted_at: string | null;
  distance_km: number | null;
  l_per_100km: number | null;
  expected_l_per_100km: number | null;
  expected_liters: number | null;
  deviation_pct: number | null;
  logged_trip_km: number | null;
  unaccounted_km: number | null;
  idle_liters: number | null;
  flag: Severity | null;
  flag_details: string[];
}

export interface FillRevision {
  revision: number;
  change_type: "created" | "updated" | "deleted" | "restored";
  changed_at: string;
  changed_by: string | null;
  reason: string | null;
  snapshot: Record<string, unknown>;
}

export interface Anomaly {
  id: string;
  kind: AnomalyKind;
  severity: Severity;
  status: AnomalyStatus;
  category: AnomalyCategory;
  truck_id: string | null;
  truck_plate: string | null;
  driver_id: string | null;
  driver_name: string | null;
  fill_id: string | null;
  occurred_at: string;
  expected_value: number | null;
  actual_value: number | null;
  deviation_pct: number | null;
  z_score: number | null;
  excess_liters: number | null;
  detail: string;
  resolution_note: string | null;
  resolved_at: string | null;
}

export interface TruckRow {
  id: string;
  plate: string;
  label: string | null;
  baseline_l_per_100km: number | null;
  baseline_is_learned: boolean;
  latest_l_per_100km: number | null;
  deviation_pct: number | null;
  fills: number;
  liters: number;
  cost: number;
  km: number;
  unaccounted_km: number;
  open_flags: number;
}

export interface DriverRow {
  id: string;
  full_name: string;
  fills: number;
  liters: number;
  km: number;
  l_per_100km: number | null;
  unaccounted_km: number;
  excess_liters: number;
  open_flags: number;
}

export interface TrendPoint {
  week_start: string;
  l_per_100km: number;
  liters: number;
  km: number;
}

export interface Dashboard {
  currency: string;
  period_days: number;
  pump_feed_live: boolean;
  gps_live: boolean;
  unexplained_liters: number;
  unexplained_cost: number;
  total_liters: number;
  total_cost: number;
  total_km: number;
  fleet_l_per_100km: number | null;
  prev_fleet_l_per_100km: number | null;
  open_review: number;
  open_investigate: number;
  open_maintenance: number;
  open_data: number;
  open_yard: number;
  tank_shortfall_liters: number;
  trend: TrendPoint[];
  trucks: TruckRow[];
  drivers: DriverRow[];
}

// ── Yard tank ────────────────────────────────────────────────

export interface TankDelivery {
  id: string;
  delivered_at: string;
  liters: number;
  supplier: string | null;
  invoice_no: string | null;
  price_per_liter: number | null;
  notes: string | null;
  cost: number | null;
}

export interface TankDip {
  id: string;
  measured_at: string;
  liters: number;
  method: "dipstick" | "gauge" | "sensor";
  notes: string | null;
}

export interface TankWindow {
  opened_at: string;
  closed_at: string;
  opening_liters: number;
  delivered_liters: number;
  dispensed_liters: number;
  expected_closing: number;
  actual_closing: number;
  variance_liters: number;
  variance_pct: number;
  is_shortfall: boolean;
  is_flagged: boolean;
}

export interface TankOverview {
  currency: string;
  period_days: number;
  current_level: number | null;
  last_dip_at: string | null;
  delivered_liters: number;
  delivered_cost: number;
  dispensed_liters: number;
  unreconciled_liters: number;
  unreconciled_cost: number;
  windows: TankWindow[];
  deliveries: TankDelivery[];
  dips: TankDip[];
}

// ── Pump devices ─────────────────────────────────────────────

export type PumpConnection = "csv" | "webhook" | "modbus" | "mqtt";
export type DispenseStatus = "matched" | "unmatched" | "duplicate" | "ignored";

export interface PumpDevice {
  id: string;
  name: string;
  make_model: string | null;
  serial_no: string | null;
  connection: PumpConnection;
  totalizer_offset_liters: number;
  totalizer_liters: number | null;
  totalizer_at: string | null;
  last_seen_at: string | null;
  is_active: boolean;
  notes: string | null;
  dispenses: number;
  unmatched: number;
}

export interface PreviewRow {
  external_ref: string;
  dispensed_at: string;
  liters: number;
  tag_code: string | null;
  user_code: string | null;
  odometer_km: number | null;
  truck_plate: string | null;
  driver_name: string | null;
  already_imported: boolean;
}

export interface ImportPreview {
  delimiter: string;
  headers: string[];
  mapping: Record<string, string>;
  total_rows: number;
  new_rows: number;
  duplicate_rows: number;
  unmatched_rows: number;
  skipped: string[];
  rows: PreviewRow[];
  unknown_tags: string[];
}

export interface ImportResult {
  batch: string;
  created: number;
  duplicates: number;
  unmatched: number;
  errors: string[];
}

export interface PumpDispenseRow {
  id: string;
  device_name: string;
  external_ref: string;
  dispensed_at: string;
  liters: number;
  tag_code: string | null;
  user_code: string | null;
  odometer_km: number | null;
  status: DispenseStatus;
  fill_id: string | null;
  note: string | null;
}

export interface Totalizer {
  device_name: string;
  totalizer_liters: number | null;
  totalizer_at: string | null;
  accounted_liters: number;
  unaccounted_liters: number | null;
  is_reconciled: boolean | null;
}

export interface PendingOdometer {
  fill_id: string;
  truck_id: string;
  truck_plate: string;
  driver_name: string | null;
  filled_at: string;
  liters: number;
  last_known_odometer: number | null;
}

// ── Reports ──────────────────────────────────────────────────

export interface RouteCostRow {
  route_id: string;
  name_en: string;
  name_ar: string | null;
  distance_km: number;
  trips: number;
  total_km: number;
  liters: number;
  cost: number;
  cost_per_km: number | null;
  cost_per_trip: number | null;
  delay_hours: number;
}

export interface RouteCostOut {
  currency: string;
  period_days: number;
  rows: RouteCostRow[];
}

export interface ScorecardFlag {
  kind: AnomalyKind;
  severity: Severity;
  status: AnomalyStatus;
  occurred_at: string;
  truck_plate: string | null;
  excess_liters: number | null;
  detail: string;
  resolution_note: string | null;
}

export interface ScorecardMonth {
  month: string;
  liters: number;
  km: number;
  l_per_100km: number | null;
}

export interface Scorecard {
  driver_id: string;
  full_name: string;
  currency: string;
  period_days: number;
  generated_at: string;
  fills: number;
  liters: number;
  km: number;
  cost: number;
  l_per_100km: number | null;
  peer_l_per_100km: number | null;
  vs_peer_pct: number | null;
  unaccounted_km: number;
  delay_hours: number;
  open_flags: number;
  confirmed_flags: number;
  cleared_flags: number;
  excess_liters: number;
  months: ScorecardMonth[];
  flags: ScorecardFlag[];
}
