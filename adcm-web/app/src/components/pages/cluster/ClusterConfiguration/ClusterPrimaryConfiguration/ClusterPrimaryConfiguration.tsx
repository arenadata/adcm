import type React from 'react';
import { useEffect } from 'react';
import { useDispatch } from '@hooks';
import { setBreadcrumbs } from '@store/adcm/breadcrumbs/breadcrumbsSlice';
import ConfigurationMain from '@commonComponents/configuration/ConfigurationMain/ConfigurationMain';
import ConfigurationFormContextProvider from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContextProvider';
import ConfigurationSubHeader from '@commonComponents/configuration/ConfigurationSubHeader/ConfigurationSubHeader';
import { canSaveConfiguration } from '@commonComponents/configuration/canSaveConfiguration';
import { useClusterPrimaryConfigurationsCompare } from '@pages/cluster/ClusterConfiguration/ClusterPrimaryConfiguration/useClusterPrimaryConfigurationsCompare';
import ConfigurationHeader from '@commonComponents/configuration/ConfigurationHeader/ConfigurationHeader';
import ConfigurationLayout from '@commonComponents/configuration/ConfigurationLayout/ConfigurationLayout';
import { RequestState } from '@models/loadState';
import ConfigurationEmptyState from '@commonComponents/configuration/ConfigurationEmptyState/ConfigurationEmptyState';
import { useClusterPrimaryConfiguration } from './useClusterPrimaryConfiguration';
import PermissionsChecker from '@commonComponents/PermissionsChecker/PermissionsChecker';
import ConfigurationMinimap from '@commonComponents/configuration/ConfigurationMinimap/ConfigurationMinimap';

const ClusterPrimaryConfiguration: React.FC = () => {
  const dispatch = useDispatch();
  const {
    cluster,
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
  } = useClusterPrimaryConfiguration();

  const compareOptions = useClusterPrimaryConfigurationsCompare();

  useEffect(() => {
    if (cluster) {
      dispatch(
        setBreadcrumbs([
          { href: '/clusters', label: 'Clusters' },
          { href: `/clusters/${cluster.id}`, label: cluster.name },
          { label: 'Configuration' },
          { label: 'Primary configuration' },
        ]),
      );
    }
  }, [cluster, dispatch]);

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

export default ClusterPrimaryConfiguration;
