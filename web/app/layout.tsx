import type { Metadata } from "next";
import { ClerkProvider, Show, UserButton } from "@clerk/nextjs";
import { Bebas_Neue, Manrope } from "next/font/google";
import { Suspense } from "react";
import Specks from "@/components/Specks";
import "./globals.css";

const display = Bebas_Neue({ weight: "400", subsets: ["latin"], variable: "--font-display" });
const body = Manrope({ subsets: ["latin"], variable: "--font-body" });

export const metadata: Metadata = {
  title: "Gym Buddy",
  description: "Ask about your training. Every number comes from your workout log and is fact-checked.",
};

// Clerk's sign-in, sign-up and account screens in the app's colours.
const clerkAppearance = {
  variables: {
    colorPrimary: "#d4ff3a",
    colorPrimaryForeground: "#0a0a0a",
    colorBackground: "#121212",
    colorForeground: "#e5e5e5",
    colorMutedForeground: "#a3a3a3",
    colorNeutral: "#e5e5e5",
    colorInput: "#0e0e0e",
    colorInputForeground: "#e5e5e5",
    colorBorder: "#2b2b2b",
    colorDanger: "#ff8a7a",
    colorModalBackdrop: "rgba(0, 0, 0, .7)",
    fontFamily: "var(--font-body), ui-sans-serif, system-ui, sans-serif",
    borderRadius: "12px",
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>
        <ClerkProvider appearance={clerkAppearance}>
          <Specks />
          <div className="topbar">
            <Suspense>
              <Show when="signed-in">
                <UserButton />
              </Show>
            </Suspense>
          </div>
          {children}
        </ClerkProvider>
      </body>
    </html>
  );
}
