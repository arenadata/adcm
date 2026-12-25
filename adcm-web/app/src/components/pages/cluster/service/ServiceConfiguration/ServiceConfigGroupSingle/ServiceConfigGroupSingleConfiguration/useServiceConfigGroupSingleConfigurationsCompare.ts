import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useServiceConfigGroupSingleConfigurationsCompare = () => {
  const cluster = useStore(({ adcm }) => adcm.cluster.cluster);
  const service = useStore(({ adcm }) => adcm.service.service);
  const serviceConfigGroup = useStore((s) => s.adcm.serviceConfigGroup.serviceConfigGroup);

  const clusterId = cluster?.id ?? service?.cluster?.id;
  const serviceId = service?.id;
  const configGroupId = serviceConfigGroup?.id;

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (configGroupId ? { objectType: 'config-group', objectId: configGroupId } : null),
    [configGroupId],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!clusterId || !service || !serviceConfigGroup) return undefined;
    return [
      { id: clusterId, type: 'cluster', name: cluster?.name ?? service.cluster.name },
      { id: service.id, type: 'service', name: service.displayName },
      { id: serviceConfigGroup.id, type: 'config_host_group', name: serviceConfigGroup.name },
    ];
  }, [cluster?.name, clusterId, service, serviceConfigGroup]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const ids = candidate ? getCompareCandidateObjectIds(candidate) : { clusterId, serviceId, configGroupId };
      if (!ids.clusterId || !ids.serviceId || !ids.configGroupId) return null;
      return {
        entityType: 'service-config-group',
        args: {
          clusterId: ids.clusterId,
          serviceId: ids.serviceId,
          configGroupId: ids.configGroupId,
          configId: selection.configId,
        },
      };
    },
    [clusterId, serviceId, configGroupId],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: configGroupId ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
