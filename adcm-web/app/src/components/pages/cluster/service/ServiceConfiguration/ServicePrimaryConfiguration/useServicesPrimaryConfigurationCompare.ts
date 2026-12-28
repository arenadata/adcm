import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useServicesPrimaryConfigurationsCompare = () => {
  const cluster = useStore(({ adcm }) => adcm.cluster.cluster);
  const service = useStore(({ adcm }) => adcm.service.service);

  const clusterId = cluster?.id ?? service?.cluster?.id;
  const serviceId = service?.id;

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (serviceId ? { objectType: 'service', objectId: serviceId } : null),
    [serviceId],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!service || !clusterId) return undefined;
    return [
      { id: clusterId, type: 'cluster', name: cluster?.name ?? service.cluster.name },
      { id: service.id, type: 'service', name: service.displayName },
    ];
  }, [cluster?.name, clusterId, service]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const ids = candidate ? getCompareCandidateObjectIds(candidate) : { clusterId, serviceId };
      if (!ids.clusterId || !ids.serviceId) return null;
      return {
        entityType: 'service',
        args: { clusterId: ids.clusterId, serviceId: ids.serviceId, configId: selection.configId },
      };
    },
    [clusterId, serviceId],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: serviceId ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
