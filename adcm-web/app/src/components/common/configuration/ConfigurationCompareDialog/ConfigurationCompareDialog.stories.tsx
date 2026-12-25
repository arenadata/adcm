import type React from 'react';
import { useMemo, useState } from 'react';
import type { Meta, StoryObj } from '@storybook/react';
import { Provider } from 'react-redux';
import { store } from '@store';
import { Button, LabeledField } from '@uikit';
import type {
  AdcmConfigCompareCandidate,
  AdcmConfigCompareSelection,
  AdcmConfiguration,
  AdcmFullConfigurationInfo,
} from '@models/adcm';
import { fieldSchema } from './CompareConfiguration.utils.test.constants';
import ConfigurationCompareTreeSelect from './ConfigurationCompareTreeSelect';
import ConfigurationCompareDialog from './ConfigurationCompareDialog';
import type { ConfigurationsCompareOptions } from './ConfigurationCompareDialog';

type Story = StoryObj<typeof ConfigurationCompareTreeSelect>;

const mockClusterCompareCandidates: AdcmConfigCompareCandidate[] = [
  {
    objects: [{ id: 2, type: 'cluster', name: 'ADS Prod' }],
    configs: [
      {
        id: 57,
        creationTime: '2026-10-15T16:10:27Z',
        description: '57',
        createdBy: 'admin',
        isCurrent: true,
      },
      {
        id: 56,
        creationTime: '2026-10-15T16:10:24Z',
        description: '56',
        createdBy: 'admin',
        isCurrent: false,
      },
    ],
  },
  {
    objects: [{ id: 3, type: 'cluster', name: 'ADS Test' }],
    configs: [
      {
        id: 72,
        creationTime: '2026-10-14T18:20:11Z',
        description: '72',
        createdBy: 'maria',
        isCurrent: true,
      },
    ],
  },
];

const mockComponentConfigGroupCompareCandidates: AdcmConfigCompareCandidate[] = [
  {
    objects: [
      { id: 2, type: 'cluster', name: 'ADS Prod' },
      { id: 10, type: 'service', name: 'Kafka' },
      { id: 15, type: 'component', name: 'Kafka Broker' },
      { id: 16, type: 'config_host_group', name: 'group1' },
    ],
    configs: [
      {
        id: 56,
        creationTime: '2026-10-15T16:10:24Z',
        description: '56',
        createdBy: 'admin',
        isCurrent: true,
      },
      {
        id: 48,
        creationTime: '2026-10-14T13:22:18Z',
        description: '48',
        createdBy: 'jsmith',
        isCurrent: false,
      },
    ],
  },
];

export default {
  title: 'uikit/Common Components/ConfigurationCompare',
  component: ConfigurationCompareTreeSelect,
  decorators: [
    (Story) => (
      <Provider store={store}>
        <div style={{ maxWidth: 480, padding: 24 }}>
          <Story />
        </div>
      </Provider>
    ),
  ],
} as Meta<typeof ConfigurationCompareTreeSelect>;

const TreeSelectDemo: React.FC<{ candidates: AdcmConfigCompareCandidate[]; label: string }> = ({
  candidates,
  label,
}) => {
  const [value, setValue] = useState<AdcmConfigCompareSelection | null>(null);

  return (
    <LabeledField label={label}>
      <ConfigurationCompareTreeSelect candidates={candidates} value={value} onChange={setValue} />
    </LabeledField>
  );
};

export const ClusterTreeSelect: Story = {
  name: 'Tree: Cluster',
  render: () => <TreeSelectDemo candidates={mockClusterCompareCandidates} label="Right Configuration" />,
};

export const ComponentConfigGroupTreeSelect: Story = {
  name: 'Tree: Component config group',
  render: () => <TreeSelectDemo candidates={mockComponentConfigGroupCompareCandidates} label="Right Configuration" />,
};

const buildMockConfiguration = (retries: number): AdcmConfiguration => ({
  schema: fieldSchema,
  attributes: {},
  configurationData: {
    someField: `retries=${retries}`,
  },
});

const buildMockFullInfo = (configId: number, retries: number, description: string): AdcmFullConfigurationInfo => ({
  id: configId,
  creationTime: '2026-10-15T16:10:27Z',
  description,
  createdBy: 'admin',
  isCurrent: false,
  configuration: buildMockConfiguration(retries),
});

const CompareDialogDemo: React.FC<{ candidates: AdcmConfigCompareCandidate[] }> = ({ candidates }) => {
  const [isOpen, setIsOpen] = useState(true);
  const [leftConfiguration, setLeftConfiguration] = useState<AdcmFullConfigurationInfo | null>(
    buildMockFullInfo(57, 80, '57'),
  );
  const [rightConfiguration, setRightConfiguration] = useState<AdcmFullConfigurationInfo | null>(
    buildMockFullInfo(56, 60, '56'),
  );

  const currentCandidateId = candidates[0]?.objects.at(-1)?.id ?? null;

  const compareOptions = useMemo<ConfigurationsCompareOptions>(
    () => ({
      leftConfiguration,
      rightConfiguration,
      compareCandidates: candidates,
      currentCandidateId,
      isCompareAvailable: candidates.length > 0,
      getLeftConfig: (selection) => {
        setLeftConfiguration(buildMockFullInfo(selection.configId, 80, String(selection.configId)));
      },
      getRightConfig: (selection) => {
        setRightConfiguration(buildMockFullInfo(selection.configId, 30, String(selection.configId)));
      },
    }),
    [candidates, currentCandidateId, leftConfiguration, rightConfiguration],
  );

  if (!isOpen || currentCandidateId == null) {
    return <Button onClick={() => setIsOpen(true)}>Open Compare configurations</Button>;
  }

  return (
    <ConfigurationCompareDialog
      leftSelection={{ configId: candidates[0].configs[0].id, candidateId: currentCandidateId }}
      rightSelection={{
        configId: candidates[0].configs[1]?.id ?? candidates[0].configs[0].id,
        candidateId: currentCandidateId,
      }}
      draftConfiguration={null}
      compareOptions={compareOptions}
      onClose={() => setIsOpen(false)}
    />
  );
};

export const CompareDialogCluster: Story = {
  name: 'Dialog: Cluster',
  decorators: [
    (Story) => (
      <Provider store={store}>
        <Story />
      </Provider>
    ),
  ],
  render: () => <CompareDialogDemo candidates={mockClusterCompareCandidates} />,
};
