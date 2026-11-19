import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import starlightLlmsTxt from 'starlight-llms-txt';

export default defineConfig({
  site: 'https://docs.jarvis-assist.help',
  integrations: [
    starlight({
      title: 'Jarvis',
      description:
        'A personal assistant for your days, money, health and goals — run through one conversation.',
      favicon: '/favicon.svg',
      customCss: ['./src/styles/custom.css'],
      lastUpdated: false,
      pagination: true,
      plugins: [
        starlightLlmsTxt({
          projectName: 'Jarvis',
          description:
            'Jarvis is a personal life-management assistant. You talk to it, and it answers questions and acts across your days, money, health and goals.',
          // llms-full.txt sorts by slug unless told otherwise; follow the
          // sidebar's reading order instead (earlier pattern = earlier).
          promote: [
            'index*',
            'start/what-is-jarvis',
            'start/getting-started',
            'start/trust-and-privacy',
            'modules/today',
            'modules/**',
            'assistant/**',
            'guides/**',
          ],
        }),
      ],
      sidebar: [
        { label: 'Start here', items: [{ autogenerate: { directory: 'start' } }] },
        { label: 'Modules', items: [{ autogenerate: { directory: 'modules' } }] },
        { label: 'How-to guides', items: [{ autogenerate: { directory: 'guides' } }] },
        { label: 'The assistant', items: [{ autogenerate: { directory: 'assistant' } }] },
      ],
    }),
  ],
});
