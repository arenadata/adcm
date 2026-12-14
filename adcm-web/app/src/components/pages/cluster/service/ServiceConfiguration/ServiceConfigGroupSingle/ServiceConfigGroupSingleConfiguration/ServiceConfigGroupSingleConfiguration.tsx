import type React from 'react';
import ConfigurationHeader from '@commonComponents/configuration/ConfigurationHeader/ConfigurationHeader';
import ConfigurationLayout from '@commonComponents/configuration/ConfigurationLayout/ConfigurationLayout';
import ConfigurationFormContextProvider from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContextProvider';
import ConfigurationMain from '@commonComponents/configuration/ConfigurationMain/ConfigurationMain';
import ConfigurationSubHeader from '@commonComponents/configuration/ConfigurationSubHeader/ConfigurationSubHeader';
import { canSaveConfiguration } from '@commonComponents/configuration/canSaveConfiguration';
import { useServiceConfigGroupSingleConfiguration } from './useServiceConfigGroupSingleConfiguration';
import { useServiceConfigGroupSingleConfigurationsCompare } from './useServiceConfigGroupSingleConfigurationsCompare';
import ConfigurationMinimap from '@commonComponents/configuration/ConfigurationMinimap/ConfigurationMinimap';

const ServiceConfigGroupSingleConfiguration: React.FC = () => {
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
  } = useServiceConfigGroupSingleConfiguration();

  const compareOptions = useServiceConfigGroupSingleConfigurationsCompare();

  return (
    <ConfigurationLayout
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
    </ConfigurationLayout>
  );
};
export default ServiceConfigGroupSingleConfiguration;
