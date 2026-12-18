// import path from 'path';

import type { StorybookConfig } from '@storybook/react-vite';
const config: StorybookConfig = {
  stories: ['../src/**/*.mdx', '../src/**/*.stories.@(js|jsx|ts|tsx)'],
  addons: [
    '@storybook/addon-links',
    '@storybook/addon-essentials',
    '@storybook/addon-interactions',
  ],
  framework: {
    name: '@storybook/react-vite',
    options: {},
  },
  typescript: {
    // Storybook 8 defaults to react-docgen, which loses props of forwardRef and generic components in autodocs
    reactDocgen: 'react-docgen-typescript',
  },
};
export default config;
