import type React from 'react';
import { useRef } from 'react';
import { useConfigurationLayoutHeight } from './useConfigurationLayoutHeight';
import s from './ConfigurationLayout.module.scss';

interface ConfigurationLayoutProps {
  versions: React.ReactNode;
  children: React.ReactNode;
  isContentLoading?: boolean;
}

const ConfigurationLayout: React.FC<ConfigurationLayoutProps> = ({ versions, children, isContentLoading = false }) => {
  const layoutRef = useRef<HTMLDivElement>(null);

  const contentRef = useRef<HTMLDivElement>(null);
  const contentHeightRef = useRef(0);
  const wasContentLoadingRef = useRef(false);

  useConfigurationLayoutHeight(layoutRef);

  // the old content is still in the DOM here
  if (isContentLoading && !wasContentLoadingRef.current) {
    contentHeightRef.current = contentRef.current?.offsetHeight ?? 0;
  }
  wasContentLoadingRef.current = isContentLoading;

  // keep the height under the spinner to save the page scroll position
  const contentStyle = isContentLoading ? { minHeight: contentHeightRef.current } : undefined;

  return (
    <div ref={layoutRef} className={s.configurationLayout}>
      <aside className={s.configurationLayout__versions}>
        <div className={s.configurationLayout__versionsSticky}>{versions}</div>
      </aside>
      <div ref={contentRef} className={s.configurationLayout__content} style={contentStyle}>
        {children}
      </div>
    </div>
  );
};

export default ConfigurationLayout;
