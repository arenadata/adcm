import type React from 'react';
import { useRef } from 'react';
import { MiniMap } from '@uikit';
import { useConfigurationFormContext } from '../ConfigurationFormContext/ConfigurationFormContext.context';
import { useMainLayoutMainContentRef } from '@hooks/useMainLayoutMainContentRef.ts';

// gap between the sticky toolbar and the minimap
const toolbarOffset = 40;

const ConfigurationMinimap = ({ children }: React.PropsWithChildren) => {
  const { toolbarHeight } = useConfigurationFormContext();
  const { wrapperRef } = useMainLayoutMainContentRef();
  const contentRef = useRef(null);

  return (
    <MiniMap
      scrollableWrapperRef={wrapperRef}
      contentWrapperRef={contentRef}
      minimapTopOffset={toolbarHeight + toolbarOffset}
    >
      <div ref={contentRef}>{children}</div>
    </MiniMap>
  );
};

export default ConfigurationMinimap;
