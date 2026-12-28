import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';
import { useServiceComponentParams } from '@pages/cluster/service/component/useServiceComponentParams';

export const useComponentPrimaryConfigurationsCompare = () => {
  const { clusterId, serviceId, componentId } = useServiceComponentParams();
  const cluster = useStore(({ adcm }) => adcm.cluster.cluster);
  const service = useStore(({ adcm }) => adcm.service.service);
  const component = useStore(({ adcm }) => adcm.serviceComponent.serviceComponent);

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (componentId ? { objectType: 'component', objectId: componentId } : null),
    [componentId],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!clusterId || !serviceId || !componentId) return undefined;
    return [
      { id: clusterId, type: 'cluster', name: cluster?.name ?? String(clusterId) },
      { id: serviceId, type: 'service', name: service?.displayName ?? String(serviceId) },
      { id: componentId, type: 'component', name: component?.displayName ?? String(componentId) },
    ];
  }, [cluster?.name, clusterId, component?.displayName, componentId, service?.displayName, serviceId]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const ids = candidate ? getCompareCandidateObjectIds(candidate) : { clusterId, serviceId, componentId };
      if (!ids.clusterId || !ids.serviceId || !ids.componentId) return null;
      return {
        entityType: 'service-component',
        args: {
          clusterId: ids.clusterId,
          serviceId: ids.serviceId,
          componentId: ids.componentId,
          configId: selection.configId,
        },
      };
    },
    [clusterId, serviceId, componentId],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: componentId || null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
