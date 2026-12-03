import { Show, SignInButton, SignUpButton } from "@clerk/nextjs";
import { Suspense } from "react";
import Dashboard from "@/components/Dashboard";

const STEPS = [
  { title: "Export from Strong", text: "Settings → Export Strong Data → CSV. Upload it once; replace it whenever you like." },
  { title: "Ask a question", text: "A weekly review, a muscle group you're neglecting, how this month compares." },
  { title: "Get a checked report", text: "Numbers are computed from your log, then a checker compares every claim with them." },
];

export default function Home() {
  return (
    <main className="page">
      <header className="hero">
        <p className="eyebrow">Gym Buddy</p>
        <h1>Ask about your training</h1>
        <p className="sub">Every number comes from your workout log and is fact-checked before you see it.</p>
      </header>

      {/* Show reads the session from the request, so it streams in inside Suspense. */}
      <Suspense>
        <Show when="signed-out">
          <div className="row cta">
            <SignUpButton mode="modal">
              <button type="button" className="btn btn-primary">Get started</button>
            </SignUpButton>
            <SignInButton mode="modal">
              <button type="button" className="btn btn-secondary">Sign in</button>
            </SignInButton>
          </div>
          <ol className="steps">
            {STEPS.map((step, i) => (
              <li key={step.title} className="panel step">
                <span className="num">0{i + 1}</span>
                <p>
                  <strong>{step.title}</strong>
                  {step.text}
                </p>
              </li>
            ))}
          </ol>
        </Show>
        <Show when="signed-in">
          <Dashboard />
        </Show>
      </Suspense>
    </main>
  );
}
