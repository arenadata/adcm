import { useCallback } from 'react';
import type { AdcmConfigCompareSelection } from '@models/adcm';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useSettingsConfigurationsCompare = () => {
  const resolveConfigArgs = useCallback(
    (selection: AdcmConfigCompareSelection): LoadEntityConfigurationArgs | null => ({
      entityType: 'settings',
      args: { configId: selection.configId },
    }),
    [],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: 0,
    currentObjectPath: [{ id: 0, type: 'cluster', name: 'Settings' }],
    candidatesArgs: null,
    resolveConfigArgs,
  });
};
