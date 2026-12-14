import type React from 'react';
import ConfigurationHeader from '@commonComponents/configuration/ConfigurationHeader/ConfigurationHeader';
import ConfigurationLayout from '@commonComponents/configuration/ConfigurationLayout/ConfigurationLayout';
import { RequestState } from '@models/loadState';
import ConfigurationFormContextProvider from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContextProvider';
import ConfigurationSubHeader from '@commonComponents/configuration/ConfigurationSubHeader/ConfigurationSubHeader';
import ConfigurationMain from '@commonComponents/configuration/ConfigurationMain/ConfigurationMain';
import ConfigurationEmptyState from '@commonComponents/configuration/ConfigurationEmptyState/ConfigurationEmptyState';
import { canSaveConfiguration } from '@commonComponents/configuration/canSaveConfiguration';
import { useServicesPrimaryConfiguration } from './useServicesPrimaryConfiguration';
import { useServicesPrimaryConfigurationsCompare } from './useServicesPrimaryConfigurationCompare';
import PermissionsChecker from '@commonComponents/PermissionsChecker/PermissionsChecker';
import ConfigurationMinimap from '@commonComponents/configuration/ConfigurationMinimap/ConfigurationMinimap';

const ServicesPrimaryConfiguration: React.FC = () => {
  const {
    configVersions,
    selectedConfigId,
    setSelectedConfigId,
    draftConfiguration,
    selectedConfiguration,
    onSave,
    onReset,
    setDraftConfiguration,
    isConfigurationLoading,
    accessCheckStatus,
    accessConfigCheckStatus,
  } = useServicesPrimaryConfiguration();

  const compareOptions = useServicesPrimaryConfigurationsCompare();

  const hasNoConfiguration = configVersions.length === 0;

  return (
    <PermissionsChecker requestState={accessCheckStatus}>
      {hasNoConfiguration ? (
        <ConfigurationEmptyState />
      ) : (
        <ConfigurationLayout
          isContentLoading={accessConfigCheckStatus === RequestState.Pending}
          versions={
            <ConfigurationHeader
              configVersions={configVersions}
              selectedConfigId={selectedConfigId}
              setSelectedConfigId={setSelectedConfigId}
              draftConfiguration={draftConfiguration}
              compareOptions={compareOptions}
            />
          }
        >
          <PermissionsChecker requestState={accessConfigCheckStatus}>
            <ConfigurationFormContextProvider>
              <ConfigurationSubHeader
                onSave={onSave}
                onRevert={onReset}
                isViewDraft={selectedConfigId === 0}
                canSave={canSaveConfiguration(selectedConfigId, configVersions)}
              />
              <ConfigurationMinimap>
                <ConfigurationMain
                  isLoading={isConfigurationLoading}
                  configuration={selectedConfiguration}
                  onChangeConfiguration={setDraftConfiguration}
                />
              </ConfigurationMinimap>
            </ConfigurationFormContextProvider>
          </PermissionsChecker>
        </ConfigurationLayout>
      )}
    </PermissionsChecker>
  );
};

export default ServicesPrimaryConfiguration;
