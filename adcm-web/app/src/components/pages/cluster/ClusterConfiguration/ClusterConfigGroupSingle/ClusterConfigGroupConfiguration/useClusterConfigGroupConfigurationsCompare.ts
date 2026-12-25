import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useClusterConfigGroupConfigurationsCompare = () => {
  const cluster = useStore(({ adcm }) => adcm.cluster.cluster);
  const clusterConfigGroup = useStore((s) => s.adcm.clusterConfigGroup.clusterConfigGroup);

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (clusterConfigGroup?.id ? { objectType: 'config-group', objectId: clusterConfigGroup.id } : null),
    [clusterConfigGroup?.id],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!cluster || !clusterConfigGroup) return undefined;
    return [
      { id: cluster.id, type: 'cluster', name: cluster.name },
      { id: clusterConfigGroup.id, type: 'config_host_group', name: clusterConfigGroup.name },
    ];
  }, [cluster, clusterConfigGroup]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const ids = candidate
        ? getCompareCandidateObjectIds(candidate)
        : { clusterId: cluster?.id, configGroupId: clusterConfigGroup?.id };
      if (!ids.clusterId || !ids.configGroupId) return null;
      return {
        entityType: 'cluster-config-group',
        args: { clusterId: ids.clusterId, configGroupId: ids.configGroupId, configId: selection.configId },
      };
    },
    [cluster?.id, clusterConfigGroup?.id],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: clusterConfigGroup?.id ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
