import type React from 'react';
import { useEffect } from 'react';
import { useDispatch } from '@hooks';
import { useComponentPrimaryConfiguration } from '@pages/cluster/service/component/ComponentPrimaryConfiguration/useComponentPrimaryConfiguration';
import { setBreadcrumbs } from '@store/adcm/breadcrumbs/breadcrumbsSlice';
import ConfigurationHeader from '@commonComponents/configuration/ConfigurationHeader/ConfigurationHeader';
import ConfigurationLayout from '@commonComponents/configuration/ConfigurationLayout/ConfigurationLayout';
import { RequestState } from '@models/loadState';
import ConfigurationFormContextProvider from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContextProvider';
import ConfigurationSubHeader from '@commonComponents/configuration/ConfigurationSubHeader/ConfigurationSubHeader';
import ConfigurationMain from '@commonComponents/configuration/ConfigurationMain/ConfigurationMain';
import ConfigurationEmptyState from '@commonComponents/configuration/ConfigurationEmptyState/ConfigurationEmptyState';
import { canSaveConfiguration } from '@commonComponents/configuration/canSaveConfiguration';
import { useComponentPrimaryConfigurationsCompare } from './useComponentPrimaryConfigurationCompare';
import PermissionsChecker from '@commonComponents/PermissionsChecker/PermissionsChecker';
import ConfigurationMinimap from '@commonComponents/configuration/ConfigurationMinimap/ConfigurationMinimap';

const ComponentPrimaryConfiguration: React.FC = () => {
  const dispatch = useDispatch();
  const {
    component,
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
  } = useComponentPrimaryConfiguration();

  const compareOptions = useComponentPrimaryConfigurationsCompare();

  useEffect(() => {
    if (component) {
      dispatch(
        setBreadcrumbs([
          { href: '/clusters', label: 'Clusters' },
          { href: `/clusters/${component.cluster.id}`, label: component.cluster.name },
          { href: `/clusters/${component.cluster.id}/services`, label: 'Services' },
          {
            href: `/clusters/${component.cluster.id}/services/${component.service.id}`,
            label: component.service.displayName,
          },
          {
            href: `/clusters/${component.cluster.id}/services/${component.service.id}/components`,
            label: 'Components',
          },
          {
            href: `/clusters/${component.cluster.id}/services/${component.service.id}/components/${component.id}`,
            label: component.displayName,
          },
          { label: 'Primary configuration' },
        ]),
      );
    }
  }, [component, dispatch]);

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

export default ComponentPrimaryConfiguration;
