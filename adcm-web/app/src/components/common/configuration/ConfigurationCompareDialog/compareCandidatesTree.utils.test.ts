import type { AdcmConfigCompareCandidate } from '@models/adcm';
import { buildCompareCandidatesTree } from './compareCandidatesTree.utils';

const clusterCandidates: AdcmConfigCompareCandidate[] = [
  {
    objects: [{ id: 2, type: 'cluster', name: 'ADS Prod' }],
    configs: [
      {
        id: 56,
        creationTime: '2026-10-15T16:10:24Z',
        description: '56',
        createdBy: 'admin',
        isCurrent: true,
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

const componentConfigGroupCandidates: AdcmConfigCompareCandidate[] = [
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
      {
        id: 31,
        creationTime: '2026-10-10T09:15:07Z',
        description: '31',
        createdBy: 'alex',
        isCurrent: false,
      },
    ],
  },
];

describe('buildCompareCandidatesTree', () => {
  it('builds flat cluster folders for cluster candidates', () => {
    const tree = buildCompareCandidatesTree(clusterCandidates);
    const folders = tree.children ?? [];

    expect(folders).toHaveLength(2);
    expect(folders[0].data.title).toBe('ADS Prod');
    expect(folders[1].data.title).toBe('ADS Test');
    expect(folders[0].children?.every((child) => child.data.kind === 'config')).toBe(true);
  });

  it('builds cluster / service / component / group path for component config groups', () => {
    const tree = buildCompareCandidatesTree(componentConfigGroupCandidates);
    const prod = tree.children?.[0];

    expect(prod?.data.title).toBe('ADS Prod');
    expect(prod?.children?.[0]?.data.title).toBe('Kafka');
    expect(prod?.children?.[0]?.children?.[0]?.data.title).toBe('Kafka Broker');
    expect(prod?.children?.[0]?.children?.[0]?.children?.[0]?.data.title).toBe('group1');

    const configs = prod?.children?.[0]?.children?.[0]?.children?.[0]?.children ?? [];
    expect(configs).toHaveLength(3);
    expect(configs[0].data.kind).toBe('config');
    expect(configs[0].data.config?.id).toBe(56);
  });
});
