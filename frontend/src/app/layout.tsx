import type { Metadata, Viewport } from "next";
import { Anek_Devanagari, JetBrains_Mono } from "next/font/google";
import { appearanceScript } from "@/lib/appearance-script";
import "./globals.css";

// Anek has matching Latin and Devanagari letters, so an answer that mixes
// English and Hindi still looks like one typeface. The browser downloads the
// Devanagari part only when an answer needs it.
const anek = Anek_Devanagari({
  variable: "--font-anek",
  subsets: ["latin"],
  // Lets headings use the wide form of the letters.
  axes: ["wdth"],
});

const jetBrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "OmniChat",
  description: "Chat with AI models using your own API key.",
};

export const viewport: Viewport = {
  // Shrink the page when the phone keyboard opens, so the message box stays visible.
  interactiveWidget: "resizes-content",
  // Phones color the bar of the browser with it. These are the page colors from globals.css.
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#060a13" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The script below changes this element before React sees it, and that is fine.
    <html lang="en" className={`${anek.variable} ${jetBrainsMono.variable} antialiased`} suppressHydrationWarning>
      <body>
        <script dangerouslySetInnerHTML={{ __html: appearanceScript }} />
        {children}
      </body>
    </html>
  );
}
