import type React from 'react';
import cn from 'classnames';
import { Icon } from '@uikit';
import Collapse from '@uikit/Collapse/Collapse';
import type { AdcmConfigCompareSelection } from '@models/adcm';
import { prepareDate } from './ConfigurationCompareDialog.helpers';
import { COMPARE_DRAFT_LABEL } from './ConfigurationCompareDialog.constants';
import type { CompareTreeNode } from './compareCandidatesTree.utils';
import s from './ConfigurationCompareTreeSelect.module.scss';

type ConfigurationCompareTreeNodesProps = {
  nodes: CompareTreeNode[];
  selected: AdcmConfigCompareSelection | null;
  expanded: Record<string, boolean>;
  onToggle: (key: string) => void;
  onSelect: (value: AdcmConfigCompareSelection) => void;
};

const ConfigurationCompareTreeNodes: React.FC<ConfigurationCompareTreeNodesProps> = ({
  nodes,
  selected,
  expanded,
  onToggle,
  onSelect,
}) => (
  <>
    {nodes.map((node) => {
      if (node.data.kind === 'config' && node.data.config && node.data.candidateId !== undefined) {
        const { config, candidateId } = node.data;
        const isSelected = selected?.configId === config.id && selected?.candidateId === candidateId;
        const isDraft = config.id === 0;

        return (
          <div
            key={node.key}
            className={cn(s.configurationCompareTreeSelect__config, {
              [s.configurationCompareTreeSelect__config_selected]: isSelected,
            })}
            onClick={() => onSelect({ configId: config.id, candidateId })}
          >
            <Icon name="doc" size={16} />
            {isDraft ? (
              COMPARE_DRAFT_LABEL
            ) : (
              <span>
                {prepareDate(config.creationTime)} - {config.description || String(config.id)}
                <span className={s.configurationCompareTreeSelect__createdBy}>{config.createdBy}</span>
              </span>
            )}
          </div>
        );
      }

      const isExpanded = expanded[node.key] ?? true;

      return (
        <div key={node.key}>
          <div className={s.configurationCompareTreeSelect__folder} onClick={() => onToggle(node.key)}>
            <Icon
              name="chevron"
              size={12}
              className={cn(s.configurationCompareTreeSelect__chevron, {
                [s.configurationCompareTreeSelect__chevron_collapsed]: !isExpanded,
              })}
            />
            <Icon name="folder" size={16} />
            <span className={s.configurationCompareTreeSelect__folderTitle}>{node.data.title}</span>
          </div>
          <Collapse isExpanded={isExpanded}>
            <div className={s.configurationCompareTreeSelect__children}>
              <ConfigurationCompareTreeNodes
                nodes={node.children ?? []}
                selected={selected}
                expanded={expanded}
                onToggle={onToggle}
                onSelect={onSelect}
              />
            </div>
          </Collapse>
        </div>
      );
    })}
  </>
);

export default ConfigurationCompareTreeNodes;
