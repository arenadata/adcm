import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useHostProviderConfigGroupConfigurationsCompare = () => {
  const hostProvider = useStore(({ adcm }) => adcm.hostProvider.hostProvider);
  const hostProviderConfigGroup = useStore((s) => s.adcm.hostProviderConfigGroup.hostProviderConfigGroup);

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (hostProviderConfigGroup?.id ? { objectType: 'config-group', objectId: hostProviderConfigGroup.id } : null),
    [hostProviderConfigGroup?.id],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!hostProvider || !hostProviderConfigGroup) return undefined;
    return [
      { id: hostProvider.id, type: 'provider', name: hostProvider.name },
      { id: hostProviderConfigGroup.id, type: 'config_host_group', name: hostProviderConfigGroup.name },
    ];
  }, [hostProvider, hostProviderConfigGroup]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const ids = candidate
        ? getCompareCandidateObjectIds(candidate)
        : { hostProviderId: hostProvider?.id, configGroupId: hostProviderConfigGroup?.id };
      if (!ids.hostProviderId || !ids.configGroupId) return null;
      return {
        entityType: 'host-provider-config-group',
        args: {
          hostProviderId: ids.hostProviderId,
          configGroupId: ids.configGroupId,
          configId: selection.configId,
        },
      };
    },
    [hostProvider?.id, hostProviderConfigGroup?.id],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: hostProviderConfigGroup?.id ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
