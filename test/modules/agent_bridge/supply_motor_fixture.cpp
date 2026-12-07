#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef SUPPLY_MOTOR_AVAILABLE
 unsigned cases=0;
 for(unsigned kind=0;kind<8;++kind)for(unsigned level=0;level<5;++level){BYTE bytes[0x38];memset(bytes,0xa5,sizeof(bytes));bool ok=SupplyMotorWriteFields(bytes,1,11366,kind,level);bool expected=(kind==2||kind==3)&&level<3;if(ok!=expected)return 2;
 if(ok){for(unsigned i=0;i<0x28;++i)if(bytes[i]!=0xa5)return 3;unsigned actor=0,province=0,type=0;memcpy(&actor,bytes+0x28,4);memcpy(&province,bytes+0x30,4);memcpy(&type,bytes+0x34,4);if(actor!=1||province!=11366||type!=kind||bytes[0x2c]||bytes[0x2d]||bytes[0x2e]!=level||bytes[0x2f]!=1)return 4;}++cases;}
 if(SupplyMotorInput(0,11366,2,1)||SupplyMotorInput(32768,11366,2,1)||SupplyMotorInput(1,0,2,1)||SupplyMotorInput(1,100001,2,1))return 5;cases+=4;
#ifdef SUPPLY_MOTOR_CATALOG_GATED
 if(strcmp(SupplyMotorActionsJson(false),"")||strcmp(SupplyMotorActionsJson(true),"\"supply.set_motorization\""))return 6;cases+=2;
#else
 puts("SUPPLY_MOTOR_CATALOG_GATE_UNAVAILABLE fixture_only=1");return 1;
#endif
 printf("SUPPLY_MOTOR_ORIGINAL_FIELD_PROFILE_OK cases=%u fixture_only=1\n",cases);return 0;
#else
 puts("SUPPLY_MOTOR_SETTING_UNAVAILABLE fixture_only=1");return 1;
#endif
}
