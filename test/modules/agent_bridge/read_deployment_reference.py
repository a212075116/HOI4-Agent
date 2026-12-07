from read_training_reference import training_reference
from read_military_reference import military_reference

def deployment_reference(pid,host):
    training=training_reference(pid,host)
    military=military_reference(pid,host)
    if training['raw']!=military['raw'] or training['country_id']!=military['country_id']:
        raise ValueError('REFERENCE_DEPLOYMENT_CONTEXT_CHANGED')
    return dict(training=training['training'],military=military)
