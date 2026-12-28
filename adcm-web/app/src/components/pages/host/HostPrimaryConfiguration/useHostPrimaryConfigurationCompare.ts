import { useMemo, useCallback } from 'react';
import { useParams } from 'react-router-dom';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useHostsPrimaryConfigurationsCompare = () => {
  const { hostId: hostIdFromUrl } = useParams();
  const hostId = Number(hostIdFromUrl);
  const host = useStore(({ adcm }) => adcm.host.host);

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (hostId ? { objectType: 'host', objectId: hostId } : null),
    [hostId],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!host) return undefined;
    return [
      { id: host.hostprovider.id, type: 'provider', name: host.hostprovider.name },
      { id: host.id, type: 'host', name: host.name },
    ];
  }, [host]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const resolvedHostId = candidate ? getCompareCandidateObjectIds(candidate).hostId : hostId;
      if (!resolvedHostId) return null;
      return { entityType: 'host', args: { hostId: resolvedHostId, configId: selection.configId } };
    },
    [hostId],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: hostId || null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
