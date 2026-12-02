export type Role = "student" | "company" | "admin" | "";

export interface Me {
  id: string;
  email: string | null;
  phone: string | null;
  full_name: string;
  role: Role;
  is_admin: boolean;
  email_verified: boolean;
  phone_verified: boolean;
  email_notifications: boolean;
  has_password: boolean;
  unread_notifications: number;
  profile:
    | { type: "student"; id: string; completion: number; photo: string | null }
    | { type: "company"; id: string; name: string; slug: string; is_verified: boolean; is_suspended: boolean; logo: string | null }
    | null;
}

export interface Option {
  value: string;
  label: string;
}
export interface City {
  id: number;
  name: string;
  state: string;
  district?: string;
  kind?: string;
  latitude?: string | number;
  longitude?: string | number;
}

/** Any Indian city, town, village or locality from /geo/places/. */
export interface Place {
  id: number;
  name: string;
  district: string;
  state: string;
  kind: "city" | "town" | "village" | "locality";
  label: string;
  population: number | null;
  is_major: boolean;
  lat: number;
  lng: number;
}
export interface Category {
  id: number;
  name: string;
  slug: string;
  icon: string;
  description: string;
  order?: number;
  is_active?: boolean;
  live_count?: number;
  n?: number;
}

export interface CompanyMini {
  id: string;
  name: string;
  slug: string;
  is_verified: boolean;
  logo: string | null;
  tagline?: string;
  description?: string;
  website?: string;
}

export interface InternshipCard {
  id: string;
  kind: "internship" | "job";
  kind_label: string;
  type_label: string;
  salary_min: number;
  salary_max: number;
  branch_name: string | null;
  slug: string;
  title: string;
  company: CompanyMini;
  category: Category;
  city: City | null;
  location: string;
  work_mode: string;
  internship_type: string;
  is_paid: boolean;
  stipend_min: number;
  stipend_max: number;
  stipend: string;
  duration_months: number | null;
  experience: string;
  deadline: string;
  days_left: number;
  published_at: string | null;
  distance_km: number | null;
  saved?: boolean;
}

export interface InternshipDetail extends InternshipCard {
  description: string;
  responsibilities: string;
  requirements: string;
  perks: string;
  perks_list: string[];
  skills: string[];
  address: string;
  openings: number;
  qualification: string;
  start_date: string | null;
  status: string;
  moderation: string;
  moderation_note: string;
  views_count: number;
  is_live: boolean;
  created_at: string;
  is_owner?: boolean;
  application?: { id: string; status: string; status_label: string } | null;
  similar?: InternshipCard[];
  n_apps?: number;
  n_new?: number;
  category_id?: number;
  city_id?: number | null;
  department?: string;
  working_hours?: string;
  learning_outcomes?: string;
  questions?: string[];
  show_recruiter?: boolean;
  offices?: { id: string; name: string; address: string; city_name: string; location: { lat: number; lng: number; precise: boolean } }[];
  location_ids?: string[];
  recruiter?: { name: string; email: string } | null;
}

export interface Paginated<T> {
  count: number;
  page: number;
  num_pages: number;
  results: T[];
  [k: string]: any;
}

export interface Interview {
  id: string;
  application_id: string;
  internship_title: string;
  company_name: string;
  student_name: string;
  round_name: string;
  scheduled_at: string;
  ends_at: string;
  duration_minutes: number;
  mode: string;
  mode_label: string;
  meeting_link: string;
  location: string;
  instructions: string;
  status: string;
  status_label: string;
  student_response: string;
  response_label: string;
  student_note: string;
  feedback?: string;
  is_upcoming: boolean;
}

export interface HistoryItem {
  from_status: string;
  to_status: string;
  to_label: string;
  note: string;
  created_at: string;
  changed_by: string | null;
}

export interface InternshipRef {
  id: string;
  title: string;
  slug: string;
  location: string;
  stipend: string;
  category_slug: string;
  company_name: string;
  company_slug: string;
  company_logo: string | null;
}

export interface Resume {
  id: string;
  title: string;
  original_filename: string;
  content_type: string;
  size: number;
  is_default: boolean;
  created_at: string;
}

export interface Notification {
  id: string;
  kind: string;
  icon: string;
  title: string;
  message: string;
  link: string;
  is_read: boolean;
  created_at: string;
}
