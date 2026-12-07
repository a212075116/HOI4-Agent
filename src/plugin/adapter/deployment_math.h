#pragma once
inline bool DeploymentInputValid(unsigned group,unsigned line,unsigned groups,unsigned lines) {
    return groups<=1024 && lines<=1024 && group<groups && line<lines;
}
