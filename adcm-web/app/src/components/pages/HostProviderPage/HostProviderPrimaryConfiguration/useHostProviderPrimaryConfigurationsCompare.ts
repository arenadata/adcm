import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useHostProviderPrimaryConfigurationsCompare = () => {
  const hostProvider = useStore(({ adcm }) => adcm.hostProvider.hostProvider);

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (hostProvider?.id ? { objectType: 'provider', objectId: hostProvider.id } : null),
    [hostProvider?.id],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(
    () => (hostProvider ? [{ id: hostProvider.id, type: 'provider', name: hostProvider.name }] : undefined),
    [hostProvider],
  );

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const hostProviderId = candidate ? getCompareCandidateObjectIds(candidate).hostProviderId : hostProvider?.id;
      if (!hostProviderId) return null;
      return {
        entityType: 'host-provider',
        args: { hostProviderId, configId: selection.configId },
      };
    },
    [hostProvider?.id],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: hostProvider?.id ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
