"use client";

import { useAuth } from "@clerk/nextjs";
import { useCallback } from "react";

/** The FastAPI backend. Inlined at build time, so set it before `next build`. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// Shapes returned by the API (see Me, ReportSummary and Report in server.py).
export type Me = {
  has_workout_data: boolean;
  workout_data_uploaded_at: string | null;
  profile_text: string;
};

export type ReportStatus = "queued" | "running" | "done" | "failed";

export type ReportSummary = {
  id: string;
  question: string;
  status: ReportStatus;
  created_at: string;
  finished_at: string | null;
};

export type Report = ReportSummary & {
  report_md: string | null; // null if no report was written: show reply instead
  reply: string | null;
  error: string | null;
};

export const inProgress = (status: ReportStatus) => status === "queued" || status === "running";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function errorMessage(res: Response): Promise<string> {
  if (res.status === 401) return "Your session has expired. Sign in again.";
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    // FastAPI validation errors are a list of {msg, ...}.
    if (Array.isArray(body.detail) && typeof body.detail[0]?.msg === "string") return body.detail[0].msg;
  } catch {
    // Not JSON: fall through.
  }
  return `Something went wrong (error ${res.status}). Please try again.`;
}

/**
 * Returns a function that calls the API as the signed-in user: it adds a fresh
 * Clerk session token to each request and turns error responses into ApiError
 * with a message fit to show.
 */
export function useApi() {
  const { getToken } = useAuth();

  return useCallback(
    async <T,>(path: string, init: RequestInit = {}): Promise<T> => {
      const token = await getToken();
      let res: Response;
      try {
        res = await fetch(`${API_URL}${path}`, {
          ...init,
          headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${token}` },
        });
      } catch {
        throw new ApiError("Can't reach the Gym Buddy server. Check your connection and try again.", 0);
      }
      if (!res.ok) throw new ApiError(await errorMessage(res), res.status);
      return (await res.json()) as T;
    },
    [getToken],
  );
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong. Please try again.";
