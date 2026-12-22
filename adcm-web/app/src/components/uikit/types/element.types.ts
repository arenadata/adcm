import type React from 'react';

type ChildProps = {
  ref?: React.Ref<HTMLElement>;
  className?: string;
  style?: React.CSSProperties;
  onClick?: (event: React.MouseEvent) => void;
};

export type ChildWithRef = React.ReactElement<ChildProps> & { ref?: React.ForwardedRef<HTMLElement> };
