import type React from 'react';
import { useEffect } from 'react';
import { useDispatch } from '@hooks';
import { setBreadcrumbs } from '@store/adcm/breadcrumbs/breadcrumbsSlice';
import ConfigurationHeader from '@commonComponents/configuration/ConfigurationHeader/ConfigurationHeader';
import ConfigurationLayout from '@commonComponents/configuration/ConfigurationLayout/ConfigurationLayout';
import { RequestState } from '@models/loadState';
import ConfigurationFormContextProvider from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContextProvider';
import ConfigurationSubHeader from '@commonComponents/configuration/ConfigurationSubHeader/ConfigurationSubHeader';
import ConfigurationMain from '@commonComponents/configuration/ConfigurationMain/ConfigurationMain';
import ConfigurationEmptyState from '@commonComponents/configuration/ConfigurationEmptyState/ConfigurationEmptyState';
import { canSaveConfiguration } from '@commonComponents/configuration/canSaveConfiguration';
import { useHostProviderPrimaryConfiguration } from '@pages/HostProviderPage/HostProviderPrimaryConfiguration/useHostProviderPrimaryConfiguration';
import { useHostProviderPrimaryConfigurationsCompare } from '@pages/HostProviderPage/HostProviderPrimaryConfiguration/useHostProviderPrimaryConfigurationsCompare';
import PermissionsChecker from '@commonComponents/PermissionsChecker/PermissionsChecker';
import ConfigurationMinimap from '@commonComponents/configuration/ConfigurationMinimap/ConfigurationMinimap';

const HostProviderPrimaryConfiguration: React.FC = () => {
  const dispatch = useDispatch();
  const {
    hostProvider,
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
  } = useHostProviderPrimaryConfiguration();

  const compareOptions = useHostProviderPrimaryConfigurationsCompare();

  useEffect(() => {
    if (hostProvider) {
      dispatch(
        setBreadcrumbs([
          { href: '/hostproviders', label: 'Hostproviders' },
          { href: `/hostproviders/${hostProvider.id}`, label: hostProvider.name },
          { label: 'Primary configuration' },
        ]),
      );
    }
  }, [hostProvider, dispatch]);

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

export default HostProviderPrimaryConfiguration;
