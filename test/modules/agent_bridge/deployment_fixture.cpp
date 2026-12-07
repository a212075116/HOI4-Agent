#include <stdio.h>
#include <initializer_list>
#ifdef DEPLOYMENT_SOURCE_AVAILABLE
#include "../../../src/plugin/adapter/deployment_math.h"
int main(){unsigned cases=0;for(unsigned g: {0u,1u,1023u,1024u})for(unsigned l: {0u,1u,1023u,1024u}){bool expected=g<1&&l<1;if(DeploymentInputValid(g,l,1,1)!=expected)return 2;++cases;}if(DeploymentInputValid(0,0,0,1)||DeploymentInputValid(0,0,1,0)||DeploymentInputValid(0,0,1025,1)||DeploymentInputValid(0,0,1,1025))return 3;printf("NORMAL_DEPLOYMENT_BOUNDARY_OK cases=%u\n",cases+4);return 0;}
#else
int main(){puts("NORMAL_DEPLOYMENT_UNAVAILABLE");return 1;}
#endif
