"use client";

import { useRef, useState } from "react";
import { type Me, messageOf, useApi } from "@/lib/api";
import { formatDate } from "@/lib/format";

/** The user's Strong export and "about you" text. Open until they've uploaded data. */
export default function YourData({ me, onChange }: { me: Me; onChange: (me: Me) => void }) {
  const api = useApi();
  const [open, setOpen] = useState(!me.has_workout_data);

  const fileInput = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [profile, setProfile] = useState(me.profile_text);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  async function upload(file: File) {
    setUploading(true);
    setUploadError(null);
    try {
      const body = new FormData();
      body.append("file", file);
      onChange(await api<Me>("/me/workout-data", { method: "PUT", body }));
    } catch (error) {
      setUploadError(messageOf(error));
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = ""; // allow choosing the same file again
    }
  }

  async function saveProfile() {
    setSaving(true);
    setProfileError(null);
    try {
      const updated = await api<Me>("/me/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile_text: profile }),
      });
      onChange(updated);
      setProfile(updated.profile_text);
      setSaved(true);
    } catch (error) {
      setProfileError(messageOf(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <details className="panel" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span className="label">Your data</span>
        <span className="summary-note">
          {me.has_workout_data
            ? `Strong export uploaded ${formatDate(me.workout_data_uploaded_at)}`
            : "Start here: upload your workouts"}
        </span>
      </summary>

      <div className="data-body">
        <div className="field">
          <span className="field-title">Workout log</span>
          <p className="hint">
            In the Strong app, go to <strong>Settings → Export Strong Data</strong> and choose <strong>CSV</strong>.
            Upload that file here. Uploading again replaces it.
          </p>
          <div className="row">
            <input
              ref={fileInput}
              type="file"
              accept=".csv,text/csv"
              className="visually-hidden"
              id="csv-file"
              onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
            />
            <button
              type="button"
              className={me.has_workout_data ? "btn btn-secondary btn-sm" : "btn btn-primary"}
              disabled={uploading}
              onClick={() => fileInput.current?.click()}
            >
              {uploading ? "Uploading…" : me.has_workout_data ? "Replace CSV" : "Upload CSV"}
            </button>
            {me.has_workout_data && !uploading && <span className="ok">✓ Uploaded</span>}
          </div>
          {uploadError && <p className="error">{uploadError}</p>}
        </div>

        <div className="field">
          <label className="field-title" htmlFor="profile">
            About you <span className="summary-note">(optional)</span>
          </label>
          <p className="hint">Your name, age, how often you train and what you&apos;re working towards. Reports use this to make advice personal.</p>
          <textarea
            id="profile"
            className="input"
            rows={4}
            maxLength={4000}
            placeholder="e.g. I'm Sam, 31. I train 4 times a week and want to get stronger on squat and bench."
            value={profile}
            onChange={(e) => {
              setProfile(e.target.value);
              setSaved(false);
            }}
          />
          <div className="row">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={saving || profile.trim() === me.profile_text}
              onClick={saveProfile}
            >
              {saving ? "Saving…" : "Save"}
            </button>
            {saved && <span className="ok">✓ Saved</span>}
          </div>
          {profileError && <p className="error">{profileError}</p>}
        </div>
      </div>
    </details>
  );
}
