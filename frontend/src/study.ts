import { request, requestFormData } from "./api";
import type { StudioExamReport } from "./types";

const base = "/api/studio/prep";
export const study = <T>(path = "", data?: unknown, method = "POST") =>
  request<T>(
    base + path,
    data === undefined
      ? { signal: AbortSignal.timeout(15000) }
      : { method, body: JSON.stringify(data), signal: AbortSignal.timeout(15000) },
  );
export const upload = <T>(id: number, body: FormData) =>
  requestFormData<T>(base + "/goals/" + id + "/import", body);
export const kinds = { choice: "单选", multi_choice: "多选", judge: "判断" };
export type Spec = Record<keyof typeof kinds, number>;
export type Goal = {
  id: number;
  name: string;
  space_id: number;
  target_date: string;
  chapter: string;
  enabled: number;
  syllabus_id?: number;
  node_id?: number;
  spec: Spec;
  pending: number;
  total: number;
};
export type Paper = {
  tool_id: number;
  goal_id: number;
  title: string;
  state: string;
  kind: string;
  total: number;
  answered: number;
  next: number;
};
export type Overview = {
  goals: Goal[];
  spaces: { id: number; name: string; target_date: string }[];
  books: { id: number; book_title: string; chapters: string[] }[];
  nodes: { id: number; space_id: number; name: string }[];
  jobs: {
    id: number;
    goal_id: number;
    kind: string;
    state: string;
    message: string;
    progress: number;
    retries: number;
  }[];
  papers: Paper[];
  attempts: {
    id: number;
    goal_id: number;
    tool_id: number;
    title: string;
    score: number;
    total: number;
    updated_at: string;
  }[];
};
export type Content = {
  prompt: string;
  options?: string[];
  bank_id: number;
  revision: number;
  source_number: number;
  source_line: number;
  source_page?: number;
  source_answers?: string[];
  answer_status: string;
  review_reason: string;
  structural_error?: boolean;
  needs_figure?: boolean;
  figure?: string;
  answer?: string;
  confirmed_at?: string;
  sources?: {
    id: number;
    name: string;
    page?: number;
    number: number;
    line: number;
    keys?: string[];
    options?: string[];
  }[];
};
export type Question = { atomType: keyof Spec; content: Content; duplicate?: boolean; conflict?: boolean };
export type Preview = {
  items: Question[];
  candidates: { name: string; number: number; notes: string[] }[];
  token: string;
  verified: number;
  pending: number;
  duplicates: number;
  pages: number;
  skipped: number[];
  issues: string[];
  existing: boolean;
};
export type Bank = {
  items: Question[];
  sources: { id: number; filename: string; created_at: string; report: string }[];
};
export type Item = {
  id: number;
  atom_type: keyof Spec;
  content: Content;
  user_state: {
    gradeStatus?: string;
    selectedIdx?: number;
    selectedIndices?: number[];
    judgePicked?: boolean;
  };
};
export type Attempt = {
  id: number;
  tool_id: number;
  title: string;
  version: number;
  kind: string;
  items: Item[];
  report?: StudioExamReport;
};
export function selected(it: Item) {
  const s = it.user_state;
  if (typeof s.judgePicked === "boolean") return [s.judgePicked ? 0 : 1];
  if (typeof s.selectedIdx === "number") return [s.selectedIdx];
  return s.selectedIndices || [];
}
export function action(p?: Paper) {
  if (!p) return "进入学习画布";
  if (p.state === "active") return p.next ? "继续第 " + p.next + " 题" : "检查并交卷";
  return p.kind === "exam" ? "开始模考" : "开始练习";
}
