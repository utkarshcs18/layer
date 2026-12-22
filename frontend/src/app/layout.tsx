import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Layer — Repository-Aware GenAI Assistant",
  description: "Connect a GitHub repository, index its syntax structure, and ask questions with verified line citations.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased bg-white text-slate-900 selection:bg-blue-100 selection:text-blue-900">
        {children}
      </body>
    </html>
  );
}
