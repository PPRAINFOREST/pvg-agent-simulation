import 'maplibre-gl/dist/maplibre-gl.css';
import { createHost } from './host';
import { createApp } from './shell';
import pvgVenue from './config/pvg-venue';

async function start(): Promise<void> {
  const host = createHost();
  (globalThis as Record<string, unknown>).__HOST__ = host;
  await createApp(host, pvgVenue);
}

void start();
