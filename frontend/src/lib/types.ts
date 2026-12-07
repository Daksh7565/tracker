// The backend's shapes (backend/app/schemas.py). Times are ISO strings in UTC.

export type Totals = {
  working: number;
  phone: number;
  idle: number;
  away: number;
  active_seconds: number;
  inactive_seconds: number;
  active_pct: number | null;
};

export type Person = {
  id: string;
  label: string;
  current_state: string; // working | phone | idle | away | left | not_monitored
  state_since: string | null;
  first_seen_at: string;
  last_seen_at: string;
  has_thumbnail: boolean;
  totals: Totals;
};

export type PeopleOut = { date: string; timezone: string; people: Person[]; unidentified: Totals };

export type TimelineSegment = {
  state: string;
  start: string;
  end: string;
  open: boolean; // still going
  capped: boolean; // away cut at the "left for the day" limit
  camera_id: string;
  session_id: string;
};

export type TimelineOut = { date: string; timezone: string; segments: TimelineSegment[]; totals: Totals };

export type DailyOut = { timezone: string; days: { date: string; totals: Totals }[] };

export type RankedPerson = { id: string; label: string; totals: Totals };

export type OverviewOut = {
  date: string;
  timezone: string;
  totals: Totals;
  people: RankedPerson[];
  unidentified: Totals;
};

// device: a camera plugged into the worker's computer (webcam, phone-as-webcam, OBS Virtual Camera), by name.
export type SourceType = "file" | "device" | "rtsp" | "browser"; // browser: source_uri is "back" or "front"

export type Camera = {
  id: string;
  name: string;
  source_type: SourceType;
  source_uri: string;
  is_active: boolean;
  running: boolean;
};

export type Session = {
  id: string;
  camera_id: string;
  camera_name: string;
  status: string; // starting | running | ended
  started_at: string;
  ended_at: string | null;
  end_reason: string | null; // stopped | switched | video_ended | worker_lost | error
  last_heartbeat_at: string | null;
  error: string | null;
  worker_id?: string | null; // the worker that ran it ("laptop", "colab"); missing from older backends
  worker_device?: string | null; // its runtime and model, e.g. "ort-cuda, yolo11m"
};

export type Worker = {
  connected: boolean;
  worker_id: string | null;
  version: string | null;
  device: string | null;
  connected_at: string | null;
  last_heartbeat_at: string | null;
  fps: number | null;
  queue: number | null;
  videos: string[];
  devices?: string[]; // cameras on the worker's computer, by name; missing from older backends
};

/** The cameras a worker last reported, which the backend keeps after it disconnects (until the backend restarts). */
export type KnownCameras = { worker_id: string; devices: string[]; at: string };

export type Status = {
  worker: Worker;
  session: Session | null;
  last_devices?: KnownCameras | null; // only while no worker is connected; missing from older backends
};

// One person in the worker's live_state message (worker/service/runner.py).
export type LivePerson = {
  track: number;
  person_id: string | null;
  label: string | null; // "Person N" once the face check has decided
  state: string | null;
  status: string; // pending | person
  visible: boolean; // false = lost for a moment
  since: string | null;
  seconds: number | null; // time in this state when the message was made
};

export type LiveState = {
  type: "live_state";
  session_id: string;
  t: string;
  fps: number | null;
  people: LivePerson[];
};
