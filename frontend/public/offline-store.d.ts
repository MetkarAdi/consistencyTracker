export type Activity = { area: "office" | "university" | "fitness" | "personal"; day: string; minutes: number;
  mode: "general" | "learning" | "practice" | "revision"; note: string; topic_id: number | null };
export type Reminder = { category: "study" | "gym" | "exams" | "office" | "weekly_reviews"; title: string;
  at: string; weekdays: number[]; date: string | null; enabled: boolean };
export type LocalEntity = { key: string; user: number; entity_id: string; kind: "activity" | "reminder";
  revision: number; payload: Activity | Reminder; pending: boolean; conflict?: { revision: number; payload?: Activity | Reminder } };
export function list(user: number): Promise<LocalEntity[]>;
export function queue(user: number, kind: "activity" | "reminder", payload: Activity | Reminder, id?: string): Promise<string>;
export function status(user: number): Promise<{ pending: number; conflicts: number }>;
export function sync(user: number, force?: boolean): Promise<void>;
export function resolveConflict(user: number, id: string, keepLocal: boolean): Promise<void>;
export function claimReminder(user: number, id: string, day: string): Promise<boolean>;
export function dueReminders(user: number): Promise<(LocalEntity & { day: string })[]>;

export function cachedTopics(user: number, update?: { id: number; name: string }[]): Promise<{ id: number; name: string }[]>;
