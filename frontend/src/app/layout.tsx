import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Daybreak — Your world, in five minutes',
  description: 'Turn your curiosity into a daily research podcast. Fresh sources, thoughtful summaries, and a voice in your inbox.'
};

export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="en"><body>{children}</body></html>;
}
