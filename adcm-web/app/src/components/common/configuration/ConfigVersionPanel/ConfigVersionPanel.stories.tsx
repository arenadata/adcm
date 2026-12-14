import type React from 'react';
import { useState } from 'react';
import type { Meta, StoryObj } from '@storybook/react';
import ConfigVersionPanel from '@commonComponents/configuration/ConfigVersionPanel/ConfigVersionPanel';
import type { ConfigVersion, SelectVersionAction } from './ConfigVersionPanel.types';

type Story = StoryObj<typeof ConfigVersionPanel>;
export default {
  title: 'uikit/Common Components/ConfigVersionPanel',
  component: ConfigVersionPanel,
} as Meta<typeof ConfigVersionPanel>;

const configs = [
  {
    id: 10,
    isCurrent: true,
    creationTime: '2023-09-27T10:29:11.735713Z',
    description: '',
    createdBy: '',
  },
  {
    id: null,
    isCurrent: false,
    creationTime: '',
    description: 'Editing mode',
    createdBy: '',
  },
  {
    id: 9,
    isCurrent: false,
    creationTime: '2023-09-27T10:29:02.053948Z',
    description: '',
    createdBy: '',
  },
  {
    id: 4,
    isCurrent: false,
    creationTime: '2023-09-27T08:37:29.465944Z',
    description: 'init',
    createdBy: '',
  },
];

const handleSelectAction = ({ action, configId }: SelectVersionAction) => {
  console.info(action, configId);
};

const ConfigVersionPanelTest: React.FC = () => {
  const [selectedConfigId, setSelectedConfigId] = useState<ConfigVersion['id']>(configs[0].id);
  return (
    <>
      <ConfigVersionPanel
        configsVersions={configs}
        onSelectAction={handleSelectAction}
        selectedConfigId={selectedConfigId}
        onSelectConfigVersion={setSelectedConfigId}
      />
    </>
  );
};

export const ConfigVersionPanelExample: Story = {
  render: () => {
    return (
      <div style={{ display: 'flex', justifyContent: 'center' }}>
        <ConfigVersionPanelTest />
      </div>
    );
  },
};
