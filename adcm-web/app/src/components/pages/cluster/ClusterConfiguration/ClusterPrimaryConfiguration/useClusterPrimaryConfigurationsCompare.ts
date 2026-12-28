import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useClusterPrimaryConfigurationsCompare = () => {
  const cluster = useStore(({ adcm }) => adcm.cluster.cluster);

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (cluster?.id ? { objectType: 'cluster', objectId: cluster.id } : null),
    [cluster?.id],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(
    () => (cluster ? [{ id: cluster.id, type: 'cluster', name: cluster.name }] : undefined),
    [cluster],
  );

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const clusterId = candidate ? getCompareCandidateObjectIds(candidate).clusterId : cluster?.id;
      if (!clusterId) return null;
      return { entityType: 'cluster', args: { clusterId, configId: selection.configId } };
    },
    [cluster?.id],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: cluster?.id ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
