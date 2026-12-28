import type { AdcmConfigShortView } from '@models/adcm';
import { dateToString } from '@utils/date/dateConvertUtils';
import { COMPARE_DRAFT_LABEL } from './ConfigurationCompareDialog.constants';
import s from './ConfigurationCompareDialog.module.scss';

export const prepareDate = (value: string) => {
  return dateToString(new Date(value), { toUtc: true });
};

export const renderConfigContent = (configId: number | null, configVersions: AdcmConfigShortView[]) => {
  if (configId === 0) {
    return COMPARE_DRAFT_LABEL;
  }

  const config = configVersions.find((c) => c.id === configId);
  if (!config) return null;

  const date = prepareDate(config.creationTime);
  const description = config.description || String(config.id);
  const createdBy = config.createdBy;

  return (
    <>
      <span>
        {date} - {description}
      </span>
      <span className={s.configurationCompareDialog__createdByField}>{createdBy}</span>
    </>
  );
};
