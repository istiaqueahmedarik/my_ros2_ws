import os
from glob import glob
from setuptools import find_packages, setup

package_name = 'joystick_udp'

setup(
    name=package_name,
    version='1.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'),
            glob(os.path.join('launch', '*launch.[pxy][yma]*'))),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='arik',
    maintainer_email='arik@todo.todo',
    description='Joystick to UDP bridge — reads /joy and sends mapped axes/buttons over UDP',
    license='MIT',
    extras_require={
        'test': ['pytest'],
    },
    entry_points={
        'console_scripts': [
            'joystick_node = joystick_udp.joystick:main',
        ],
    },
)
